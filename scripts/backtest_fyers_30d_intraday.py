"""
Exact 30-calendar-day (21 trading sessions: 2026-11-30 .. 2026-12-29) Fyers 1m backtest
for ALL live intraday Confluence Combos, Liquidity Sweeps, FVG Morning Short, and gappey.
(Excludes pre-open and swing strategies.)

Uses exact live rules, 1m stop-first exits, 0.06% round-trip MIS friction, and reports:
  - n, wins, losses, WR with 95% Wilson CI, PF, E(R) (R = Net PnL / Initial Cash Risk), Net PnL
  - Train (< 2026-12-15) vs OOS (>= 2026-12-15)
  - Individual trade list saved to data/fyers_30d_intraday_report.json
"""

from __future__ import annotations

import json
import math
import pickle
import sys
import time
import warnings
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", category=DeprecationWarning)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend_py.engine.fyers_engine import fyers_engine

CACHE_PATH = ROOT / "data" / "fyers_30d_1m_cache.pkl"
OUT_PATH = ROOT / "data" / "fyers_30d_intraday_report.json"
FROM_DATE = "2026-11-29"
TO_DATE = "2026-12-29"
SPLIT_DATE = "2026-12-15"
CAP = 100000.0
MIS_COST = 0.0006


def wilson_ci(wins: int, n: int, z: float = 1.96) -> List[float]:
    if n <= 0:
        return [0.0, 0.0]
    p = wins / n
    den = 1.0 + z * z / n
    ctr = (p + z * z / (2.0 * n)) / den
    hlf = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / den
    return [round(max(0.0, ctr - hlf) * 100.0, 1), round(min(1.0, ctr + hlf) * 100.0, 1)]


def find_eqh_cluster(highs: List[float], tol: float = 0.003, min_touches: int = 2) -> float:
    pos = [x for x in highs if x > 0]
    if len(pos) < min_touches:
        return 0.0
    best = 0.0
    for anchor in pos:
        grp = [x for x in pos if abs(x - anchor) / max(x, anchor) <= tol]
        if len(grp) >= min_touches:
            lvl = max(grp)
            if lvl > best:
                best = lvl
    return best


def calc_vah(df_day: pd.DataFrame, bins: int = 24) -> float:
    if df_day.empty:
        return 0.0
    lo = float(df_day["low"].min())
    hi = float(df_day["high"].max())
    if hi <= lo:
        return 0.0
    step = (hi - lo) / bins
    hist = np.zeros(bins, dtype=float)
    tp = (df_day["high"].to_numpy() + df_day["low"].to_numpy() + df_day["close"].to_numpy()) / 3.0
    vol = df_day["volume"].to_numpy()
    idx = np.clip(((tp - lo) / step).astype(int), 0, bins - 1)
    np.add.at(hist, idx, vol)
    tot = float(hist.sum())
    if tot <= 0:
        return 0.0
    pi = int(np.argmax(hist))
    acc = hist[pi]
    li = ri = pi
    while acc < 0.70 * tot and (li > 0 or ri < bins - 1):
        lv = hist[li - 1] if li > 0 else -1.0
        rv = hist[ri + 1] if ri < bins - 1 else -1.0
        if rv >= lv and ri < bins - 1:
            ri += 1
            acc += hist[ri]
        elif li > 0:
            li -= 1
            acc += hist[li]
        else:
            break
    return lo + (ri + 1) * step


def load_or_fetch_30d(syms: List[str]) -> Dict[str, pd.DataFrame]:
    if CACHE_PATH.exists():
        print(f"Loading cached Fyers 30D 1m data from {CACHE_PATH}...", flush=True)
        with open(CACHE_PATH, "rb") as f:
            return pickle.load(f)
    if not fyers_engine.is_connected():
        raise RuntimeError("Fyers is not connected!")
    data: Dict[str, pd.DataFrame] = {}
    t0 = time.time()
    print(f"Fetching 30D 1m candles from Fyers for {len(syms)} F&O symbols ({FROM_DATE}..{TO_DATE})...", flush=True)
    for i, sym in enumerate(syms, 1):
        try:
            bars = fyers_engine.get_historical_candles(sym, FROM_DATE, TO_DATE, "1m")
            if bars and len(bars) >= 200:
                df = pd.DataFrame(bars)
                df["dt"] = pd.to_datetime(df["date"]).dt.tz_localize(None)
                df = df.set_index("dt")[["open", "high", "low", "close", "volume"]].astype(float).sort_index()
                df = df[~df.index.duplicated(keep="last")]
                # Keep regular session only
                hm = df.index.strftime("%H:%M")
                df = df[(hm >= "09:15") & (hm <= "15:29")]
                if len(df) >= 200:
                    data[sym] = df
        except Exception as exc:
            print(f"  warn {sym}: {exc}", flush=True)
        if i % 25 == 0 or i == len(syms):
            print(f"  fetched {i}/{len(syms)} (ok={len(data)}, elapsed={time.time()-t0:.0f}s)", flush=True)
    with open(CACHE_PATH, "wb") as f:
        pickle.dump(data, f)
    print(f"Saved {len(data)} symbols to {CACHE_PATH}", flush=True)
    return data


def sim_1m_trade(
    df_day: pd.DataFrame,
    entry_pos: int,
    side: str,
    ep: float,
    sl: float,
    tgt: Optional[float],
    no_be: bool = False,
    exit_hhmm: str = "15:25",
) -> Tuple[str, float, float, float]:
    """Stop-first 1m exit simulation. Returns (status, exit_price, net_pnl, r_mult)."""
    risk = abs(sl - ep)
    if ep <= 0 or risk <= 1e-6:
        return "BAD", ep, 0.0, 0.0
    sub = df_day.iloc[entry_pos + 1 :]
    cur_sl = sl
    be_hit = False
    be_sl = ep * (1.0 - MIS_COST) if side == "SHORT" else ep * (1.0 + MIS_COST)
    ex_p = float(df_day["close"].iloc[entry_pos])
    st = "EOD_1525"
    if len(sub) > 0:
        his = sub["high"].to_numpy()
        los = sub["low"].to_numpy()
        cls = sub["close"].to_numpy()
        hms = sub.index.strftime("%H:%M").to_numpy()
        for k in range(len(sub)):
            hi, lo, cl, hm = float(his[k]), float(los[k]), float(cls[k]), str(hms[k])
            if side == "SHORT":
                if hi >= cur_sl:
                    ex_p, st = cur_sl, ("BE" if be_hit else "SL")
                    break
                if tgt is not None and lo <= tgt:
                    ex_p, st = tgt, "TARGET"
                    break
                if not no_be and not be_hit and (ep - lo) >= risk:
                    be_hit = True
                    cur_sl = be_sl
            else:
                if lo <= cur_sl:
                    ex_p, st = cur_sl, ("BE" if be_hit else "SL")
                    break
                if tgt is not None and hi >= tgt:
                    ex_p, st = tgt, "TARGET"
                    break
                if not no_be and not be_hit and (hi - ep) >= risk:
                    be_hit = True
                    cur_sl = be_sl
            if hm >= exit_hhmm:
                ex_p, st = cl, "EOD_1525"
                break
        else:
            ex_p = float(cls[-1])
    raw_ret = ((ep - ex_p) / ep) if side == "SHORT" else ((ex_p - ep) / ep)
    net_ret = raw_ret - MIS_COST
    net_pnl = CAP * net_ret
    r_mult = net_pnl / (CAP * (risk / ep))
    return st, round(ex_p, 2), round(net_pnl, 2), round(r_mult, 4)


def summarize(trades: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"n": 0, "wins": 0, "losses": 0, "wr": 0.0, "wr_ci": [0.0, 0.0], "pf": 0.0, "er": 0.0, "pnl": 0.0}
    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] <= 0]
    gw = sum(t["pnl"] for t in wins)
    gl = abs(sum(t["pnl"] for t in losses))
    return {
        "n": n,
        "wins": len(wins),
        "losses": len(losses),
        "wr": round(len(wins) / n * 100.0, 1),
        "wr_ci": wilson_ci(len(wins), n),
        "pf": round(gw / gl, 2) if gl > 0 else (99.0 if gw > 0 else 0.0),
        "er": round(float(np.mean([t["r"] for t in trades])), 3),
        "pnl": round(sum(t["pnl"] for t in trades), 2),
    }


def main() -> None:
    fno_raw = json.loads((ROOT / "data" / "fno_underlyings.json").read_text(encoding="utf-8"))
    syms = fno_raw if isinstance(fno_raw, list) else fno_raw.get("symbols", [])
    m1_map = load_or_fetch_30d(syms)

    # Precompute daily breadth across loaded symbols (by date, snapshot at 10:30 / day close)
    all_dates = sorted({d for df in m1_map.values() for d in df.index.strftime("%Y-%m-%d").unique()})
    print(f"Loaded {len(m1_map)} symbols across {len(all_dates)} sessions: {all_dates[0]} .. {all_dates[-1]}", flush=True)

    # Load prior highs from data/ohlcv_angel only if contiguous (none expected), so rely on Fyers 21d + angel_day_hl
    hl_days = {}
    hl_p = ROOT / "data" / "angel_day_hl.json"
    if hl_p.exists():
        hl_days = json.loads(hl_p.read_text(encoding="utf-8")).get("days") or {}

    # Track breadth per (date, 15m_bar_time)
    b_up: Dict[Tuple[str, str], int] = defaultdict(int)
    b_tot: Dict[Tuple[str, str], int] = defaultdict(int)
    for sym, df1 in m1_map.items():
        b15 = df1.resample("15min", origin="start_day", offset="15min").agg({
            "open": "first", "close": "last"
        }).dropna()
        d_arr = b15.index.strftime("%Y-%m-%d")
        t_arr = b15.index.strftime("%H:%M")
        first_open: Dict[str, float] = {}
        for i in range(len(b15)):
            dd, tt = str(d_arr[i]), str(t_arr[i])
            if dd not in first_open:
                first_open[dd] = float(b15["open"].iloc[i])
            o0 = first_open[dd]
            cl = float(b15["close"].iloc[i])
            if o0 > 0:
                b_tot[(dd, tt)] += 1
                if cl > o0:
                    b_up[(dd, tt)] += 1

    trades_by_sid: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for sym, df1 in m1_map.items():
        df15 = df1.resample("15min", origin="start_day", offset="15min").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "high", "low", "close"])
        if len(df15) < 40:
            continue
        pc15 = df15["close"].shift(1)
        tr15 = np.maximum(df15["high"] - df15["low"], np.maximum((df15["high"] - pc15).abs(), (df15["low"] - pc15).abs()))
        df15["atr14"] = tr15.rolling(14).mean()
        df15["vol20"] = df15["volume"].rolling(20).median().shift(1)

        df5 = df1.resample("5min", origin="start_day", offset="15min").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "high", "low", "close"])
        pc5 = df5["close"].shift(1)
        tr5 = np.maximum(df5["high"] - df5["low"], np.maximum((df5["high"] - pc5).abs(), (df5["low"] - pc5).abs()))
        df5["atr14"] = tr5.rolling(14).mean()
        df5["vol20"] = df5["volume"].rolling(20).mean().shift(1)
        df5["ema50"] = df5["close"].ewm(span=50, adjust=False).mean()

        days1 = {d: g for d, g in df1.groupby(df1.index.strftime("%Y-%m-%d"))}
        days15 = {d: g for d, g in df15.groupby(df15.index.strftime("%Y-%m-%d"))}
        days5 = {d: g for d, g in df5.groupby(df5.index.strftime("%Y-%m-%d"))}
        s_days = sorted(days1.keys())

        # Rolling daily highs/volumes
        day_hi_map = {d: float(g["high"].max()) for d, g in days1.items()}
        day_vol_map = {d: float(g["volume"].sum()) for d, g in days1.items()}
        day_ret_map = {d: ((float(g["close"].iloc[-1]) - float(g["open"].iloc[0])) / float(g["open"].iloc[0]) * 100.0) if float(g["open"].iloc[0]) > 0 else 0.0 for d, g in days1.items()}

        for di in range(1, len(s_days)):
            d = s_days[di]
            prev_d = s_days[di - 1]
            g1 = days1[d]
            g15 = days15.get(d)
            g5 = days5.get(d)
            p1 = days1.get(prev_d)
            if g15 is None or len(g15) < 6 or p1 is None or len(p1) < 30:
                continue

            pdh = float(p1["high"].max())
            p_close = float(p1["close"].iloc[-1])
            p_red = float(p1["close"].iloc[-1]) < float(p1["open"].iloc[0])
            p_ret = day_ret_map[prev_d]
            p_vah = calc_vah(p1)
            prev_vols = [day_vol_map[s_days[k]] for k in range(max(0, di - 11), di - 1) if day_vol_map[s_days[k]] > 0]
            pd_rvol = (day_vol_map[prev_d] / float(np.mean(prev_vols))) if prev_vols else 0.0

            prior_hi_list = [day_hi_map[s_days[k]] for k in range(max(0, di - 60), di)]
            h3_max = max(prior_hi_list[-3:]) if len(prior_hi_list) >= 3 else pdh
            h5_max = max(prior_hi_list[-5:]) if len(prior_hi_list) >= 5 else 0.0
            h15_max = max(prior_hi_list[-15:]) if len(prior_hi_list) >= 15 else 0.0
            h20_max = max(prior_hi_list[-20:]) if len(prior_hi_list) >= 20 else 0.0
            eqh_2d = 0.0
            if len(prior_hi_list) >= 2:
                h1_, h2_ = prior_hi_list[-1], prior_hi_list[-2]
                hm = max(h1_, h2_)
                if hm > 0 and abs(h1_ - h2_) / hm <= 0.003:
                    eqh_2d = hm
            eqh_3d = find_eqh_cluster(prior_hi_list[-3:], 0.003, 2) if len(prior_hi_list) >= 3 else 0.0
            eqh_15d = find_eqh_cluster(prior_hi_list[-15:], 0.003, 2) if len(prior_hi_list) >= 15 else 0.0
            eqh_3d_08 = find_eqh_cluster(prior_hi_list[-3:], 0.008, 2) if len(prior_hi_list) >= 3 else 0.0

            orb_hi = float(g15["high"].iloc[0]) if g15.index[0].strftime("%H:%M") == "09:15" else 0.0

            # Build 1m session CVD proxy & lookup
            m1_hms = g1.index.strftime("%H:%M").tolist()
            m1_idx = {hm: pos for pos, hm in enumerate(m1_hms)}
            m1_o = g1["open"].to_numpy()
            m1_c = g1["close"].to_numpy()
            m1_v = g1["volume"].to_numpy()
            m1_signed = np.where(m1_c > m1_o, m1_v, np.where(m1_c < m1_o, -m1_v, 0.0))
            m1_cvd = np.cumsum(m1_signed)

            def last_5m_delta(end_hm: str) -> float:
                pos_end = m1_idx.get(end_hm)
                if pos_end is None:
                    # find last bar strictly before end_hm
                    cands = [i for i, hm in enumerate(m1_hms) if hm < end_hm]
                    if not cands:
                        return 0.0
                    pos_end = cands[-1] + 1
                pos_start = max(0, pos_end - 5)
                bv = sum(float(m1_v[k]) for k in range(pos_start, pos_end) if m1_c[k] >= m1_o[k])
                sv = sum(float(m1_v[k]) for k in range(pos_start, pos_end) if m1_c[k] < m1_o[k])
                return (100.0 * (bv - sv) / (bv + sv)) if (bv + sv) > 0 else 0.0

            def sess_cvd_before(end_hm: str) -> float:
                cands = [i for i, hm in enumerate(m1_hms) if hm < end_hm]
                return float(m1_cvd[cands[-1]]) if cands else 0.0

            def confirm_1m(end_hm: str, lvl: float) -> Optional[Tuple[int, str, float]]:
                em = int(end_hm[:2]) * 60 + int(end_hm[3:5])
                for pos, hm in enumerate(m1_hms):
                    lm = int(hm[:2]) * 60 + int(hm[3:5])
                    if em <= lm <= em + 1:
                        if float(m1_c[pos]) < float(m1_o[pos]) and float(m1_c[pos]) < lvl:
                            return pos, hm, float(m1_c[pos])
                return None

            taken: set = set()
            def fire(sid: str, side: str, pos: int, tm: str, ep: float, sl: float, tgt: Optional[float], no_be: bool = False):
                if sid in taken:
                    return
                st, ex_p, pnl, r_m = sim_1m_trade(g1, pos, side, ep, sl, tgt, no_be=no_be, exit_hhmm="15:25")
                if st == "BAD":
                    return
                taken.add(sid)
                trades_by_sid[sid].append({
                    "date": d, "time": tm, "sym": sym, "side": side,
                    "ep": round(ep, 2), "sl": round(sl, 2), "tgt": round(tgt, 2) if tgt else None,
                    "ex": ex_p, "status": st, "pnl": pnl, "r": r_m,
                })

            # Running VWAP on 15m
            tp15 = (g15["high"] + g15["low"] + g15["close"]) / 3.0
            cv15 = g15["volume"].cumsum()
            vwap15 = (tp15 * g15["volume"]).cumsum() / cv15.replace(0, np.nan)
            prior_max_hi = 0.0

            for bi in range(len(g15)):
                ts = g15.index[bi]
                t_hm = ts.strftime("%H:%M")
                o, h, l, c, v = float(g15["open"].iloc[bi]), float(g15["high"].iloc[bi]), float(g15["low"].iloc[bi]), float(g15["close"].iloc[bi]), float(g15["volume"].iloc[bi])
                atr = float(g15["atr14"].iloc[bi]) if pd.notna(g15["atr14"].iloc[bi]) else 0.0
                v20 = float(g15["vol20"].iloc[bi]) if pd.notna(g15["vol20"].iloc[bi]) else 0.0
                vw = float(vwap15.iloc[bi]) if pd.notna(vwap15.iloc[bi]) else 0.0
                if bi > 0 and "09:30" <= t_hm <= "14:30" and atr > 0 and v20 > 0 and h > l:
                    vr = v / v20
                    if 2.0 <= vr <= 20.0:
                        hi_w = (h - max(o, c)) / (h - l)
                        b0 = int(t_hm[:2]) * 60 + int(t_hm[3:5])
                        end_hm = f"{(b0 + 15) // 60:02d}:{(b0 + 15) % 60:02d}"
                        d5 = last_5m_delta(end_hm)
                        cvd_now = sess_cvd_before(end_hm)
                        pdh_fresh = pdh > 0 and prior_max_hi < pdh
                        h3_fresh = h3_max > 0 and (orb_hi <= 0 or orb_hi < h3_max)
                        tot_b = b_tot.get((d, t_hm), 0)
                        mkt_bull = (tot_b >= 100 and (b_up.get((d, t_hm), 0) / tot_b * 100.0) > 55.0)
                        not_leader = (p_ret <= 1.5)
                        is_morn = (t_hm <= "11:15")  # bar ends <= 11:30

                        # Helper for standard SHORT sweep with 1m confirm
                        def try_short(sid: str, lvl: float, min_w: float, pierce_atr: float, d5_lim: float,
                                      sl_m: float, r_m: float, min_rp: float, max_rp: float,
                                      no_be: bool = False, extra_ok: bool = True, min_tgt_pct: float = 0.010):
                            if sid in taken or not extra_ok or lvl <= 0 or hi_w < min_w or d5 > d5_lim:
                                return
                            if not (h > lvl and c < lvl and (h - lvl) >= pierce_atr * atr):
                                return
                            cf = confirm_1m(end_hm, lvl)
                            if cf is None:
                                return
                            pos, c_hm, ep = cf
                            sl = round(h + sl_m * atr, 2)
                            rp = (sl - ep) / ep if ep > 0 else 0.0
                            if not (min_rp <= rp <= max_rp):
                                return
                            tgt = round(ep - max(r_m * (sl - ep), ep * min_tgt_pct), 2)
                            fire(sid, "SHORT", pos, c_hm, ep, sl, tgt, no_be=no_be)

                        # --- COMBOS (no_be=True) ---
                        c3_ok = pdh_fresh and vw > 0 and c < vw
                        try_short("intraday_15m_c3_pdh_vwap_d10", pdh, 0.70, 0.15, -10.0, 0.5, 0.75, 0.003, 0.035, no_be=True, extra_ok=c3_ok, min_tgt_pct=0.005)
                        c4_ok = c3_ok and (pd_rvol >= 2.0)
                        try_short("intraday_15m_c4_pdh_vwap", pdh, 0.70, 0.15, -10.0, 0.5, 0.75, 0.003, 0.035, no_be=True, extra_ok=c4_ok, min_tgt_pct=0.005)
                        try_short("intraday_15m_c5_pdh_red_vwap", pdh, 0.70, 0.15, -10.0, 0.5, 0.75, 0.003, 0.035, no_be=True, extra_ok=(c4_ok and p_red), min_tgt_pct=0.005)
                        try_short("intraday_15m_c7_pdh_h3_vwap", pdh, 0.70, 0.15, -10.0, 0.5, 0.75, 0.003, 0.035, no_be=True, extra_ok=(c4_ok and h3_max > 0 and h > h3_max and c < h3_max), min_tgt_pct=0.005)
                        try_short("intraday_of2_pdh_vah_vwap", pdh, 0.70, 0.15, -10.0, 0.5, 1.00, 0.003, 0.035, no_be=True, extra_ok=(c4_ok and p_vah > 0 and pdh >= p_vah), min_tgt_pct=0.005)
                        try_short("intraday_15m_smc5_pdh_cvd", pdh, 0.70, 0.15, -10.0, 0.5, 1.50, 0.003, 0.035, no_be=True, extra_ok=(c3_ok and cvd_now < 0), min_tgt_pct=0.005)

                        # --- SWEEP V5 & V9 ---
                        lvl_v5 = pdh if (pdh_fresh and h > pdh and c < pdh) else (orb_hi if (t_hm >= "09:45" and orb_hi > 0 and h > orb_hi and c < orb_hi) else 0.0)
                        try_short("intraday_15m_sweep_v5", lvl_v5, 0.70, 0.15, -10.0, 0.5, 2.0, 0.010, 0.030, extra_ok=(cvd_now < 0))
                        try_short("intraday_15m_sweep_v9", h3_max, 0.70, 0.25, -30.0, 0.5, 2.0, 0.010, 0.030)
                        try_short("intraday_15m_pdh_red_sweep", pdh, 0.70, 0.0, -15.0, 0.5, 2.0, 0.010, 0.030, extra_ok=p_red)

                        # --- MORNING-ONLY + BREADTH + LEADER GUARDED SWEEPS (our live upgraded rules!) ---
                        filt_ok = is_morn and (not mkt_bull) and not_leader
                        ah_cands = [x for x in (pdh, orb_hi, h3_max, eqh_3d_08) if x > 0 and h > x and c < x]
                        try_short("intraday_15m_sweep_allhighs", max(ah_cands) if ah_cands else 0.0, 0.65, 0.0, -10.0, 0.5, 2.0, 0.010, 0.025, extra_ok=filt_ok, min_tgt_pct=0.008)
                        try_short("intraday_mtf_20d_sweep", h20_max, 0.65, 0.0, -10.0, 0.5, 2.0, 0.010, 0.030, extra_ok=filt_ok, min_tgt_pct=0.008)
                        try_short("intraday_v1_5d_sweep", h5_max, 0.70, 0.0, -10.0, 0.5, 2.0, 0.010, 0.030, extra_ok=(filt_ok and (orb_hi <= 0 or orb_hi < h5_max)))
                        try_short("intraday_v1_15d_sweep", h15_max, 0.70, 0.0, -10.0, 0.5, 2.0, 0.010, 0.030, extra_ok=(filt_ok and (orb_hi <= 0 or orb_hi < h15_max)))
                        try_short("intraday_eqh_2d_sweep", eqh_2d, 0.70, 0.25, -10.0, 0.75, 2.0, 0.010, 0.030, extra_ok=(filt_ok and (orb_hi <= 0 or orb_hi < eqh_2d)))
                        try_short("intraday_eqh_3d_sweep", eqh_3d, 0.70, 0.25, -10.0, 0.75, 2.0, 0.010, 0.030, extra_ok=(filt_ok and (orb_hi <= 0 or orb_hi < eqh_3d)))
                        try_short("intraday_eqh_15d_sweep", eqh_15d, 0.70, 0.25, -10.0, 0.75, 2.0, 0.010, 0.030, extra_ok=(filt_ok and (orb_hi <= 0 or orb_hi < eqh_15d)))
                if h > prior_max_hi:
                    prior_max_hi = h

            # --- 5m INTRADAY: FVG Morning Short & gappey ---
            if g5 is not None and len(g5) >= 12:
                tp5 = (g5["high"] + g5["low"] + g5["close"]) / 3.0
                vw5_s = (tp5 * g5["volume"]).cumsum() / g5["volume"].cumsum().replace(0, np.nan)
                d_open5 = float(g5["open"].iloc[0])
                gap5 = (d_open5 - p_close) / p_close if p_close > 0 else 0.0
                # gappey (09:20-09:35 LONG)
                if 0.015 <= gap5 <= 0.040 and g5.index[0].strftime("%H:%M") == "09:15":
                    orb5_hi = float(g5["high"].iloc[0])
                    for j in range(1, min(4, len(g5))):
                        hm5 = g5.index[j].strftime("%H:%M")
                        if not ("09:20" <= hm5 <= "09:30"):
                            continue
                        o5, h5, l5, c5, v5 = [float(g5[col].iloc[j]) for col in ("open", "high", "low", "close", "volume")]
                        v20_5 = float(g5["vol20"].iloc[j]) if pd.notna(g5["vol20"].iloc[j]) else 0.0
                        atr5 = float(g5["atr14"].iloc[j]) if pd.notna(g5["atr14"].iloc[j]) else 0.0
                        vw5 = float(vw5_s.iloc[j]) if pd.notna(vw5_s.iloc[j]) else 0.0
                        if h5 <= l5 or v20_5 <= 0 or atr5 <= 0:
                            continue
                        vr5 = v5 / v20_5
                        hi_w5 = (h5 - max(o5, c5)) / (h5 - l5)
                        body5 = abs(c5 - o5) / (h5 - l5)
                        d5_p = ((2.0 * (c5 - l5) / (h5 - l5)) - 1.0) * 100.0
                        if vr5 >= 3.0 and c5 > o5 and body5 >= 0.50 and hi_w5 <= 0.25 and d5_p >= 10.0 and c5 > vw5 and o5 <= orb5_hi and c5 > orb5_hi:
                            sl5 = round(l5 - 1.2 * atr5, 2)
                            rp5 = (c5 - sl5) / c5
                            if 0.003 <= rp5 <= 0.030:
                                tgt5 = round(c5 + 1.1 * (c5 - sl5), 2)
                                em5 = f"{(int(hm5[:2])*60 + int(hm5[3:5]) + 5)//60:02d}:{(int(hm5[:2])*60 + int(hm5[3:5]) + 5)%60:02d}"
                                pos5 = m1_idx.get(em5)
                                if pos5 is not None:
                                    fire("intraday_gappey_5m_orb", "LONG", pos5, em5, c5, sl5, tgt5)
                                    break
                # FVG Morning Short (09:30-11:30)
                zone = None
                for j in range(2, len(g5)):
                    hm5 = g5.index[j].strftime("%H:%M")
                    m_min = int(hm5[:2]) * 60 + int(hm5[3:5])
                    o5, h5, l5, c5, v5 = [float(g5[col].iloc[j]) for col in ("open", "high", "low", "close", "volume")]
                    if j >= 10 and zone is not None:
                        if j - zone["i"] > 12 or m_min > 870:
                            zone = None
                        elif h5 >= zone["lo"]:
                            if c5 > zone["hi"]:
                                zone = None
                            elif c5 < o5 and c5 < zone["mid"]:
                                z_cur = zone
                                zone = None
                                if 570 <= m_min <= 690 and d_open5 > 0 and c5 > d_open5 and z_cur["rvol"] >= 1.0:
                                    vw5 = float(vw5_s.iloc[j]) if pd.notna(vw5_s.iloc[j]) else 0.0
                                    em50 = float(g5["ema50"].iloc[j]) if pd.notna(g5["ema50"].iloc[j]) else 0.0
                                    if vw5 > 0 and em50 > 0 and not (c5 < vw5 and c5 < em50):
                                        sl_f = round(z_cur["hi"] + 0.2 * z_cur["atr"], 2)
                                        rp_f = (sl_f - c5) / c5
                                        if 0.003 <= rp_f <= 0.025:
                                            tgt_f = round(c5 - 2.0 * (sl_f - c5), 2)
                                            em_f = f"{(m_min+5)//60:02d}:{(m_min+5)%60:02d}"
                                            pos_f = m1_idx.get(em_f)
                                            if pos_f is not None:
                                                fire("intraday_fvg_morning_short", "SHORT", pos_f, em_f, c5, sl_f, tgt_f)
                    if m_min <= 870 and float(g5["low"].iloc[j - 2]) > h5 and float(g5["close"].iloc[j - 1]) < float(g5["open"].iloc[j - 1]):
                        lo_z, hi_z = h5, float(g5["low"].iloc[j - 2])
                        atr5 = float(g5["atr14"].iloc[j]) if pd.notna(g5["atr14"].iloc[j]) else 0.0
                        v20_p = float(g5["vol20"].iloc[j - 1]) if pd.notna(g5["vol20"].iloc[j - 1]) else 0.0
                        if hi_z > lo_z and atr5 > 0 and v20_p > 0:
                            zone = {"i": j, "lo": lo_z, "hi": hi_z, "mid": 0.5 * (lo_z + hi_z),
                                    "atr": atr5, "rvol": float(g5["volume"].iloc[j - 1]) / v20_p}

    # Build summary
    sids_order = [
        "intraday_15m_c3_pdh_vwap_d10",
        "intraday_15m_c4_pdh_vwap",
        "intraday_15m_c5_pdh_red_vwap",
        "intraday_15m_c7_pdh_h3_vwap",
        "intraday_of2_pdh_vah_vwap",
        "intraday_15m_smc5_pdh_cvd",
        "intraday_15m_sweep_v5",
        "intraday_15m_sweep_v9",
        "intraday_15m_pdh_red_sweep",
        "intraday_15m_sweep_allhighs",
        "intraday_mtf_20d_sweep",
        "intraday_v1_5d_sweep",
        "intraday_v1_15d_sweep",
        "intraday_eqh_2d_sweep",
        "intraday_eqh_3d_sweep",
        "intraday_eqh_15d_sweep",
        "intraday_fvg_morning_short",
        "intraday_gappey_5m_orb",
    ]
    summary = {}
    print(f"\n=== FYERS 30-DAY INTRADAY BACKTEST ({all_dates[0]} .. {all_dates[-1]}, {len(m1_map)} F&O, NO PRE-OPEN/SWING) ===")
    print(f"{'Strategy':<30} {'N':>4} {'W/L':>7} {'WR% (95%CI)':>18} {'PF':>5} {'E(R)':>7} {'NetPnL':>10} | {'IS PF':>5} {'OOS PF':>6}")
    for sid in sids_order:
        tr = trades_by_sid.get(sid, [])
        all_s = summarize(tr)
        is_s = summarize([t for t in tr if t["date"] < SPLIT_DATE])
        oos_s = summarize([t for t in tr if t["date"] >= SPLIT_DATE])
        summary[sid] = {"all": all_s, "train": is_s, "oos": oos_s}
        ci_txt = f"{all_s['wr']:4.1f}% ({all_s['wr_ci'][0]:4.1f}-{all_s['wr_ci'][1]:4.1f})"
        print(f"{sid:<30} {all_s['n']:>4} {all_s['wins']:>3}/{all_s['losses']:<3} {ci_txt:>18} {all_s['pf']:>5.2f} {all_s['er']:>+7.3f} {all_s['pnl']:>+10.2f} | {is_s['pf']:>5.2f} {oos_s['pf']:>6.2f}")

    OUT_PATH.write_text(json.dumps({
        "from_date": FROM_DATE,
        "to_date": TO_DATE,
        "sessions": all_dates,
        "split_date": SPLIT_DATE,
        "symbols_loaded": len(m1_map),
        "friction_pct": MIS_COST * 100,
        "r_definition": "R = Net PnL / Initial Cash Risk",
        "summary": summary,
        "trades": dict(trades_by_sid),
    }, indent=2), encoding="utf-8")
    print(f"\nSaved full report to {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
