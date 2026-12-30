"""
scripts/backtest_fvg_orderflow_filtered.py
------------------------------------------
Search for a filtered FVG and Order-Flow intraday strategy on NSE 1-minute data.

What is measured
----------------
* Signals are read on 5-minute bars resampled from data/ohlcv_1m_full.
* Order flow is a proxy from 1-minute OHLCV (no tick tape exists here):
  each 1m bar splits volume by where it closed inside its range, shrunk 0.5
  (the repo's own close-position estimator). delta_pct is in [-50, +50].
* FVG = 3-bar wick gap on 5m. Entry = next 5m open after a retest bar that
  closes back in the gap direction. Stop = far side of the gap + 0.2 ATR.
* Order-flow patterns = absorption, delta burst, stacked 1m imbalance,
  CVD divergence. Same next-open entry and ATR-buffer stop.
* Exits are resolved on 1-MINUTE bars (stop first on ambiguous bars), target
  at 1.5R or 2.0R, forced exit at 15:10 IST. Cost 0.06% round trip (MIS).
* Train: date < 2025-10-01. Out-of-sample: date >= 2025-10-01. Nothing is
  picked from OOS; all variants are reported.
* Every variant is also checked for trades/day. The user needs MORE THAN ONE
  trade per day, so top-N-per-day selections (N=2,3,5) are measured too.

    python -u scripts/backtest_fvg_orderflow_filtered.py
"""

import json
import math
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))

try:
    import orjson

    def _load_json(path):
        return orjson.loads(Path(path).read_bytes())
except Exception:  # pragma: no cover
    def _load_json(path):
        return json.loads(Path(path).read_text(encoding="utf-8"))

from backtest_scalping_5m_100stocks import (
    CAP_PER_TRADE,
    MIS_COST,
    TRAIN_CUTOFF,
    calc_stats,
    get_top100_symbols,
)

OUT_PATH = Path(os.environ.get("BT_OUT", "data/fvg_orderflow_filtered_backtest.json"))
CAND_OUT = os.environ.get("CAND_OUT", "scratch/fvg_of_candidates.pkl")
UNIVERSE_TOP = int(os.environ.get("UNIVERSE_TOP", "80"))
D1M = Path("data/ohlcv_1m_full")

RRS = (1.5, 2.0)
MIN_RISK = 0.003
MAX_RISK = 0.025

M0930 = 9 * 60 + 30
M1130 = 11 * 60 + 30
M1430 = 14 * 60 + 30
M1435 = 14 * 60 + 35
M1510 = 15 * 60 + 10


def atr_series(h, l, c, n=14):
    pc = np.empty_like(c)
    pc[0] = c[0]
    pc[1:] = c[:-1]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    return pd.Series(tr).rolling(n).mean().to_numpy()


def sim_two_targets(H, L, C, idx_entry, side, entry_px, stop_px, idx_eod):
    """Resolve 1.5R and 2.0R on 1-minute bars. Stop is checked before target."""
    risk = abs(entry_px - stop_px)
    if risk <= 1e-9 or entry_px <= 0 or idx_entry >= idx_eod:
        return None
    active = {rr: entry_px + side * rr * risk for rr in RRS}
    done = {}
    exit_ts = None
    last_k = idx_entry
    for k in range(idx_entry, idx_eod + 1):
        last_k = k
        hi = H[k]
        lo = L[k]
        if side == 1:
            if lo <= stop_px:
                for rr in list(active):
                    done[rr] = (stop_px, "SL", k)
                active.clear()
                break
            for rr in list(active):
                if hi >= active[rr]:
                    done[rr] = (active[rr], "TGT", k)
                    del active[rr]
        else:
            if hi >= stop_px:
                for rr in list(active):
                    done[rr] = (stop_px, "SL", k)
                active.clear()
                break
            for rr in list(active):
                if lo <= active[rr]:
                    done[rr] = (active[rr], "TGT", k)
                    del active[rr]
        if not active:
            break
    for rr in list(active):
        done[rr] = (C[idx_eod], "EOD", idx_eod)
    out = {"risk_pct": risk / entry_px, "exit_k": last_k}
    for rr in RRS:
        px, why, k = done[rr]
        raw = (px - entry_px) / entry_px if side == 1 else (entry_px - px) / entry_px
        net = raw - MIS_COST
        out[f"net{rr}"] = net
        out[f"r{rr}"] = net / (risk / entry_px)
        out[f"why{rr}"] = why
        out[f"exit_k{rr}"] = k
    return out


def scan_symbol(sym, fvg_trades, of_trades, all_dates):
    raw = _load_json(D1M / f"{sym}.json").get("candles", [])
    if len(raw) < 10000:
        return False
    df1 = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][: len(raw[0])])
    df1["dt"] = pd.to_datetime(df1["ts"])
    df1 = df1.set_index("dt").sort_index()
    df1 = df1[~df1.index.duplicated(keep="last")]
    # keep regular session only
    mins = df1.index.hour * 60 + df1.index.minute
    df1 = df1[(mins >= 9 * 60 + 15) & (mins <= 15 * 60 + 29)]
    if len(df1) < 10000:
        return False

    O1 = df1["open"].to_numpy(dtype=float)
    H1 = df1["high"].to_numpy(dtype=float)
    L1 = df1["low"].to_numpy(dtype=float)
    C1 = df1["close"].to_numpy(dtype=float)
    V1 = df1["volume"].to_numpy(dtype=float)
    idx_ns = df1.index.asi8

    rng1 = np.maximum(H1 - L1, 1e-9)
    bf = np.clip((C1 - L1) / rng1, 0.0, 1.0)
    delta1 = V1 * (bf - 0.5)          # close-position estimator, shrunk 0.5
    buy_bar1 = (bf >= 0.70).astype(float)
    sell_bar1 = (bf <= 0.30).astype(float)

    df5 = pd.DataFrame({
        "open": O1, "high": H1, "low": L1, "close": C1, "volume": V1,
        "delta": delta1, "buy_bars": buy_bar1, "sell_bars": sell_bar1,
    }, index=df1.index).resample("5min", label="left", closed="left").agg({
        "open": "first", "high": "max", "low": "min", "close": "last",
        "volume": "sum", "delta": "sum", "buy_bars": "sum", "sell_bars": "sum",
    }).dropna(subset=["open", "close", "volume"])
    if len(df5) < 500:
        return False

    O = df5["open"].to_numpy(dtype=float)
    H = df5["high"].to_numpy(dtype=float)
    L = df5["low"].to_numpy(dtype=float)
    C = df5["close"].to_numpy(dtype=float)
    V = df5["volume"].to_numpy(dtype=float)
    DEL = df5["delta"].to_numpy(dtype=float)
    BB = df5["buy_bars"].to_numpy(dtype=float)
    SB = df5["sell_bars"].to_numpy(dtype=float)
    dates = df5.index.strftime("%Y-%m-%d").to_numpy()
    minute_vals = (df5.index.hour * 60 + df5.index.minute).to_numpy()

    ATR = atr_series(H, L, C, 14)
    EMA20 = df5["close"].ewm(span=20, adjust=False).mean().to_numpy()
    EMA50 = df5["close"].ewm(span=50, adjust=False).mean().to_numpy()
    VOL20 = df5["volume"].rolling(20).mean().shift(1).to_numpy()
    RVOL = np.where(VOL20 > 0, V / VOL20, np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        DELTA_PCT = np.where(V > 0, DEL / V * 100.0, 0.0)
    IBS = np.where((H - L) > 0, (C - L) / np.maximum(H - L, 1e-9), 0.5)

    # session VWAP and CVD (per day) - keep the same index for groupby alignment
    d5 = pd.Series(dates, index=df5.index)
    tmp_tpv = pd.Series((H + L + C) / 3.0 * V, index=df5.index).groupby(d5).cumsum().to_numpy()
    tmp_v = pd.Series(V, index=df5.index).groupby(d5).cumsum().replace(0, np.nan).to_numpy()
    vwap = tmp_tpv / tmp_v
    cvd = pd.Series(DEL, index=df5.index).groupby(d5).cumsum().to_numpy()

    hi10_prev = pd.Series(H).rolling(10).max().shift(1).to_numpy()
    lo10_prev = pd.Series(L).rolling(10).min().shift(1).to_numpy()
    hi12_prev = pd.Series(H).rolling(12).max().shift(1).to_numpy()
    lo12_prev = pd.Series(L).rolling(12).min().shift(1).to_numpy()

    # 1m minute values for EOD lookup
    min1 = (df1.index.hour * 60 + df1.index.minute).to_numpy()
    date1 = df1.index.strftime("%Y-%m-%d").to_numpy()
    elig_mask = min1 <= M1510
    eod_idx_map = pd.DataFrame({
        "d": date1[elig_mask], "idx": np.nonzero(elig_mask)[0],
    }).groupby("d")["idx"].max().to_dict()

    # day context: gap, move from open, position in day range, ATR%
    _d1 = pd.DataFrame({"o": O1, "h": H1, "l": L1, "c": C1}, index=df1.index).groupby(date1).agg(
        {"o": "first", "c": "last"})
    _d1["pc"] = _d1["c"].shift(1)
    gap_map = ((_d1["o"] - _d1["pc"]) / _d1["pc"] * 100.0).to_dict()
    day_open5 = pd.Series(O, index=df5.index).groupby(d5).transform("first").to_numpy()
    day_hi5 = pd.Series(H, index=df5.index).groupby(d5).cummax().to_numpy()
    day_lo5 = pd.Series(L, index=df5.index).groupby(d5).cummin().to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        day_ret = np.where(day_open5 > 0, (C - day_open5) / day_open5 * 100.0, 0.0)
        pos_rng = np.where((day_hi5 - day_lo5) > 0,
                           (C - day_lo5) / np.maximum(day_hi5 - day_lo5, 1e-9), 0.5)
        atr_pct = np.where(C > 0, ATR / C * 100.0, 0.0)

    # 5m timestamp -> 1m index
    ts5_ns = df5.index.asi8

    def idx1_for_ts(ts_ns):
        j = int(np.searchsorted(idx_ns, ts_ns, side="left"))
        if j >= len(idx_ns):
            return None
        if idx_ns[j] != ts_ns:
            return None
        return j

    def add_trade(bucket, d_str, side, sig_i, trig_i, entry_i5, entry_px, stop_px,
                  meta, score):
        d = str(dates[sig_i])
        if d not in eod_idx_map:
            return
        ts_entry = int(ts5_ns[entry_i5])
        idx1 = idx1_for_ts(ts_entry)
        if idx1 is None:
            return
        eod = eod_idx_map[d]
        if idx1 > eod:
            return
        res = sim_two_targets(H1, L1, C1, idx1, side, entry_px, stop_px, eod)
        if res is None:
            return
        if not (MIN_RISK <= res["risk_pct"] <= MAX_RISK):
            return
        rec = {
            "date": d, "sym": sym, "side": int(side),
            "sig_ts": int(ts5_ns[sig_i]),
            "trig_ts": int(ts5_ns[trig_i]),
            "entry_ts": ts_entry,
            "entry_i1": idx1,
            "exit_ts": int(idx_ns[min(res["exit_k1.5"], res["exit_k2.0"])]),
            "risk_pct": res["risk_pct"],
            "score": float(score),
            "net1.5": res["net1.5"], "net2.0": res["net2.0"],
            "r1.5": res["r1.5"], "r2.0": res["r2.0"],
            "why1.5": res["why1.5"], "why2.0": res["why2.0"],
            "time_sig": int(minute_vals[sig_i]),
            "time_trig": int(minute_vals[trig_i]),
        }
        rec.update(meta)
        bucket.append(rec)

    # ------------------------------------------------------------- FVG scan
    for d_str in pd.unique(dates):
        day_idx = np.nonzero(dates == d_str)[0]
        if len(day_idx) < 20:
            continue
        all_dates.add(d_str)
        first, last = int(day_idx[0]), int(day_idx[-1])
        zones = {"L": None, "S": None}

        for i in range(first + 3, last + 1):
            t_i = int(minute_vals[i])
            if i >= first + 10:
                # check retest of active zones on bar i FIRST (zone formed earlier)
                for side_key in ("L", "S"):
                    z = zones[side_key]
                    if z is None:
                        continue
                    if i - z["i"] > 12 or t_i > M1430:
                        zones[side_key] = None
                        continue
                    side = 1 if side_key == "L" else -1
                    touched = (L[i] <= z["hi"]) if side == 1 else (H[i] >= z["lo"])
                    if not touched:
                        # invalid if close beyond far edge before touch
                        if (side == 1 and C[i] < z["lo"]) or (side == -1 and C[i] > z["hi"]):
                            zones[side_key] = None
                        continue
                    if side == 1:
                        invalid = C[i] < z["lo"]
                        confirm = (C[i] > O[i]) and (C[i] > z["mid"])
                    else:
                        invalid = C[i] > z["hi"]
                        confirm = (C[i] < O[i]) and (C[i] < z["mid"])
                    if invalid:
                        zones[side_key] = None
                        continue
                    if confirm:
                        entry_i5 = i + 1
                        p_t = int(minute_vals[i])
                        if entry_i5 <= last and minute_vals[entry_i5] <= M1435:
                            entry_px = float(O[entry_i5])
                            if side == 1:
                                stop_px = float(z["lo"] - 0.2 * z["atr"])
                                score = z["gap_atr"] * min(max(z["rvol"], 0.1), 3.0) * (
                                    1.0 + max(z["delta"], 0.0) / 25.0) * (1.0 + 0.5 * z["bos"])
                            else:
                                stop_px = float(z["hi"] + 0.2 * z["atr"])
                                score = z["gap_atr"] * min(max(z["rvol"], 0.1), 3.0) * (
                                    1.0 + max(z["delta"], 0.0) / 25.0) * (1.0 + 0.5 * z["bos"])
                            d_al = (DELTA_PCT[i] * side)
                            imb = (BB[i] if side == 1 else SB[i]) / 5.0
                            trend = 1 if ((side == 1 and C[i] > vwap[i] and C[i] > EMA50[i]) or
                                          (side == -1 and C[i] < vwap[i] and C[i] < EMA50[i])) else 0
                            cvd_slope = (cvd[i] - cvd[max(first, i - 3)]) * side
                            meta = {
                                "pat": "FVG", "side": side,
                                "gap_atr": float(z["gap_atr"]),
                                "body_atr": float(z["body_atr"]),
                                "body_frac": float(z["body_frac"]),
                                "rvol_disp": float(z["rvol"]),
                                "delta_disp": float(z["delta"]),
                                "bos": int(z["bos"]),
                                "sweep": int(z["sweep"]),
                                "rvol_trig": float(RVOL[i]) if np.isfinite(RVOL[i]) else 0.0,
                                "delta_trig": float(d_al),
                                "imb_trig": float(imb),
                                "trend": int(trend),
                                "cvd_slope": float(cvd_slope),
                                "morning": int(M0930 <= p_t <= M1130),
                                "session_ok": int(M0930 <= p_t <= M1430),
                                "gap_pct": float(gap_map.get(str(dates[i]), 0.0) or 0.0),
                                "day_ret": float(day_ret[i]),
                                "pos_rng": float(pos_rng[i]),
                                "atr_pct": float(atr_pct[i]),
                            }
                            add_trade(fvg_trades, d_str, side, i, i, entry_i5, entry_px,
                                      stop_px, meta, score)
                        zones[side_key] = None

            # detect new FVG completing at bar i (bars i-2, i-1, i)
            if i >= first + 2 and t_i <= M1430:
                mid = i - 1
                if not (np.isfinite(ATR[i]) and ATR[i] > 0 and np.isfinite(EMA50[i])):
                    continue
                rng_mid = max(H[mid] - L[mid], 1e-9)
                body_mid = abs(C[mid] - O[mid])
                body_frac = body_mid / rng_mid
                body_atr = body_mid / ATR[mid] if np.isfinite(ATR[mid]) and ATR[mid] > 0 else 0.0
                rvol_mid = float(RVOL[mid]) if np.isfinite(RVOL[mid]) else 0.0
                d_mid = float(DELTA_PCT[mid])
                if L[i] > H[i - 2] and C[mid] > O[mid]:
                    lo_z, hi_z = float(H[i - 2]), float(L[i])
                    if hi_z > lo_z:
                        bos = 1 if (np.isfinite(hi10_prev[mid]) and C[mid] > hi10_prev[mid]) else 0
                        sweep = 1 if (np.isfinite(lo10_prev[mid]) and
                                      float(np.min(L[max(first, i - 3):i])) < lo10_prev[mid]) else 0
                        zones["L"] = {
                            "i": i, "lo": lo_z, "hi": hi_z, "mid": 0.5 * (lo_z + hi_z),
                            "atr": float(ATR[i]), "rvol": rvol_mid, "delta": d_mid,
                            "gap_atr": (hi_z - lo_z) / ATR[i], "body_atr": body_atr,
                            "body_frac": body_frac, "bos": bos, "sweep": sweep,
                        }
                elif H[i] < L[i - 2] and C[mid] < O[mid]:
                    lo_z, hi_z = float(H[i]), float(L[i - 2])
                    if hi_z > lo_z:
                        bos = 1 if (np.isfinite(lo10_prev[mid]) and C[mid] < lo10_prev[mid]) else 0
                        sweep = 1 if (np.isfinite(hi10_prev[mid]) and
                                      float(np.max(H[max(first, i - 3):i])) > hi10_prev[mid]) else 0
                        zones["S"] = {
                            "i": i, "lo": lo_z, "hi": hi_z, "mid": 0.5 * (lo_z + hi_z),
                            "atr": float(ATR[i]), "rvol": rvol_mid, "delta": -d_mid,
                            "gap_atr": (hi_z - lo_z) / ATR[i], "body_atr": body_atr,
                            "body_frac": body_frac, "bos": bos, "sweep": sweep,
                        }

        # --------------------------------------------------- Order flow scan
        for i in range(first + 12, last):
            t_i = int(minute_vals[i])
            if t_i < M0930 or t_i > M1430:
                continue
            if minute_vals[i + 1] > M1435:
                continue
            if not (np.isfinite(ATR[i]) and ATR[i] > 0):
                continue
            rv = float(RVOL[i]) if np.isfinite(RVOL[i]) else 0.0
            dp = float(DELTA_PCT[i])
            dp_prev = float(DELTA_PCT[i - 1])
            ibs = float(IBS[i])
            entry_i5 = i + 1
            entry_px = float(O[entry_i5])
            trendL = 1 if (C[i] > vwap[i] and C[i] > EMA50[i]) else 0
            trendS = 1 if (C[i] < vwap[i] and C[i] < EMA50[i]) else 0
            bosL = 1 if (np.isfinite(hi10_prev[i]) and C[i] > hi10_prev[i]) else 0
            bosS = 1 if (np.isfinite(lo10_prev[i]) and C[i] < lo10_prev[i]) else 0
            morning = int(M0930 <= t_i <= M1130)

            def of_add(pat, side, stop_px, meta, score):
                base = dict(
                    pat=pat, side=side, rvol=rv, delta=dp * side,
                    delta_prev=dp_prev * side, ibs=ibs,
                    trend=int(trendL if side == 1 else trendS),
                    bos=int(bosL if side == 1 else bosS),
                    morning=morning, session_ok=1,
                    imb_frac=float((BB[i] if side == 1 else SB[i]) / 5.0),
                    cvd_slope=float((cvd[i] - cvd[max(first, i - 3)]) * side),
                    day_ret=float(day_ret[i] * side),
                    pos_rng=float(pos_rng[i] if side == 1 else 1.0 - pos_rng[i]),
                    atr_pct=float(atr_pct[i]),
                    gap_pct=float((gap_map.get(str(dates[i]), 0.0) or 0.0) * side),
                    time_sig=t_i,
                )
                base.update(meta)
                add_trade(of_trades, d_str, side, i, i, entry_i5, entry_px,
                          stop_px, base, score)

            # 1. Absorption: opposing 1m delta, but the 5m bar closes strong
            if dp <= -8.0 and ibs >= 0.50 and C[i] >= O[i]:
                stop = float(L[i] - 0.2 * ATR[i])
                of_add("ABSORPTION", 1, stop, {}, rv * abs(dp))
            elif dp >= 8.0 and ibs <= 0.50 and C[i] <= O[i]:
                stop = float(H[i] + 0.2 * ATR[i])
                of_add("ABSORPTION", -1, stop, {}, rv * abs(dp))

            # 2. Delta burst: two bars of aligned strong delta
            if dp >= 10.0 and (dp + dp_prev) >= 18.0 and C[i] > O[i]:
                stop = float(min(L[i], L[i - 1]) - 0.2 * ATR[i])
                of_add("DELTA_BURST", 1, stop, {}, rv * (dp + max(dp_prev, 0.0)))
            elif dp <= -10.0 and (dp + dp_prev) <= -18.0 and C[i] < O[i]:
                stop = float(max(H[i], H[i - 1]) + 0.2 * ATR[i])
                of_add("DELTA_BURST", -1, stop, {}, rv * (abs(dp) + max(-dp_prev, 0.0)))

            # 3. Stacked 1m imbalance inside the 5m bar
            if BB[i] >= 4 and C[i] > O[i]:
                stop = float(L[i] - 0.2 * ATR[i])
                of_add("STACKED_IMB", 1, stop, {}, rv * BB[i])
            elif SB[i] >= 4 and C[i] < O[i]:
                stop = float(H[i] + 0.2 * ATR[i])
                of_add("STACKED_IMB", -1, stop, {}, rv * SB[i])

            # 4. CVD divergence at a 12-bar extreme
            if (np.isfinite(lo12_prev[i]) and L[i] <= lo12_prev[i]
                    and cvd[i] > cvd[i - 4] and dp >= 5.0 and C[i] > O[i]):
                stop = float(L[i] - 0.2 * ATR[i])
                of_add("CVD_DIV", 1, stop, {}, rv * dp)
            elif (np.isfinite(hi12_prev[i]) and H[i] >= hi12_prev[i]
                    and cvd[i] < cvd[i - 4] and dp <= -5.0 and C[i] < O[i]):
                stop = float(H[i] + 0.2 * ATR[i])
                of_add("CVD_DIV", -1, stop, {}, rv * abs(dp))

    return True


# --------------------------------------------------------------- evaluation
def non_overlap(trades):
    """Max one concurrent trade per symbol."""
    out = []
    last_exit = {}
    for t in sorted(trades, key=lambda x: (x["entry_ts"], x["sym"])):
        sym = t["sym"]
        if sym in last_exit and t["entry_ts"] < last_exit[sym]:
            continue
        out.append(t)
        last_exit[sym] = t["exit_ts"]
    return out


def top_n_per_day(trades, n, uniq_symbol=True):
    by_day = defaultdict(list)
    for t in trades:
        by_day[t["date"]].append(t)
    out = []
    for d, arr in by_day.items():
        arr.sort(key=lambda x: -x["score"])
        picked = []
        seen = set()
        for t in arr:
            if uniq_symbol and t["sym"] in seen:
                continue
            picked.append(t)
            seen.add(t["sym"])
            if len(picked) >= n:
                break
        out.extend(picked)
    return out


def eval_variant(name, trades, rr, days_all, days_tr, days_oos, extra_meta=None):
    if not trades:
        return {"name": name, "rr": rr, "n": 0}
    def conv(sub):
        return [{"net_pnl": t[f"net{rr}"] * CAP_PER_TRADE, "r": t[f"r{rr}"],
                 "date": t["date"]} for t in sub]
    is_t = [t for t in trades if t["date"] < TRAIN_CUTOFF]
    oos_t = [t for t in trades if t["date"] >= TRAIN_CUTOFF]
    st_all = calc_stats(conv(trades), days_all, "ALL")
    st_tr = calc_stats(conv(is_t), days_tr, "TRAIN")
    st_os = calc_stats(conv(oos_t), days_oos, "OOS")
    # day coverage
    per_day = defaultdict(int)
    for t in trades:
        per_day[t["date"]] += 1
    if per_day:
        counts = list(per_day.values())
        share_ge2 = sum(1 for c in counts if c >= 2) / len(counts) * 100.0
        max_day = max(counts)
    else:
        share_ge2, max_day = 0.0, 0
    out = {
        "name": name, "rr": rr,
        "n": st_all["trades"], "calls_per_day": st_all["calls_per_day"],
        "share_days_ge2_trades": round(share_ge2, 1),
        "max_trades_in_a_day": int(max_day),
        "all": st_all, "train": st_tr, "oos": st_os,
    }
    if extra_meta:
        out["meta"] = extra_meta
    return out


def main():
    t0 = time.time()
    u = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8")).get("stocks", [])
    u = sorted(u, key=lambda x: -float(x.get("avgTurnoverCr") or x.get("turnoverCr") or 0.0))
    syms = [x["symbol"] for x in u if (D1M / f"{x['symbol']}.json").exists()][:UNIVERSE_TOP]
    print(f"Universe: top-{len(syms)} liquid NSE stocks (files exist) from universe_filtered.json", flush=True)

    fvg_trades = []
    of_trades = []
    all_dates = set()
    used = 0
    for k, sym in enumerate(syms, 1):
        try:
            ok = scan_symbol(sym, fvg_trades, of_trades, all_dates)
        except Exception as e:
            print(f"  ! {sym}: {type(e).__name__}: {e}", flush=True)
            ok = False
        if ok:
            used += 1
        if k % 10 == 0 or k == len(syms):
            print(f"  {k}/{len(syms)} symbols | used {used} | FVG cand {len(fvg_trades)} "
                  f"| OF cand {len(of_trades)} ({time.time() - t0:.0f}s)", flush=True)

    days_all = len(all_dates)
    days_tr = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    days_oos = days_all - days_tr
    print(f"\nSymbols used: {used} | trading days: {days_all} "
          f"(train {days_tr}, OOS {days_oos})", flush=True)
    print(f"Raw FVG candidates: {len(fvg_trades)} | Raw OF candidates: {len(of_trades)}", flush=True)

    # ------------------------------------------------ define variants
    def ft(cond):
        return [t for t in fvg_trades if cond(t)]

    def ot(pat, cond):
        return [t for t in of_trades if t["pat"] == pat and cond(t)]

    fvg_variants = {
        "FVG_RAW": non_overlap(ft(lambda t: t["session_ok"])),
        "FVG_TREND": non_overlap(ft(lambda t: t["session_ok"] and t["trend"] == 1)),
        "FVG_TREND_RVOL": non_overlap(ft(
            lambda t: t["session_ok"] and t["trend"] == 1 and t["rvol_disp"] >= 1.5)),
        "FVG_QUAL": non_overlap(ft(
            lambda t: (t["session_ok"] and t["trend"] == 1 and t["rvol_disp"] >= 1.5
                       and t["gap_atr"] >= 0.15 and t["body_frac"] >= 0.6
                       and t["body_atr"] >= 0.5))),
        "FVG_QUAL_BOS": non_overlap(ft(
            lambda t: (t["session_ok"] and t["trend"] == 1 and t["rvol_disp"] >= 1.5
                       and t["gap_atr"] >= 0.15 and t["body_frac"] >= 0.6
                       and t["body_atr"] >= 0.5 and t["bos"] == 1))),
        "FVG_QUAL_DELTA": non_overlap(ft(
            lambda t: (t["session_ok"] and t["trend"] == 1 and t["rvol_disp"] >= 1.5
                       and t["gap_atr"] >= 0.15 and t["body_frac"] >= 0.6
                       and t["body_atr"] >= 0.5 and t["delta_disp"] >= 10
                       and t["delta_trig"] >= 0))),
        "FVG_CONFLUENCE": non_overlap(ft(
            lambda t: (t["session_ok"] and t["trend"] == 1 and t["rvol_disp"] >= 1.5
                       and t["gap_atr"] >= 0.15 and t["body_frac"] >= 0.6
                       and t["body_atr"] >= 0.5 and t["bos"] == 1
                       and t["delta_disp"] >= 10 and t["delta_trig"] >= 0
                       and t["cvd_slope"] >= 0 and t["rvol_trig"] >= 1.0))),
        "FVG_CONFLUENCE_MORN": non_overlap(ft(
            lambda t: (t["session_ok"] and t["morning"] == 1 and t["trend"] == 1
                       and t["rvol_disp"] >= 1.5 and t["gap_atr"] >= 0.15
                       and t["body_frac"] >= 0.6 and t["body_atr"] >= 0.5
                       and t["bos"] == 1 and t["delta_disp"] >= 10
                       and t["delta_trig"] >= 0 and t["cvd_slope"] >= 0
                       and t["rvol_trig"] >= 1.0))),
        "FVG_CONFLUENCE_STRICT": non_overlap(ft(
            lambda t: (t["session_ok"] and t["trend"] == 1 and t["rvol_disp"] >= 1.8
                       and t["gap_atr"] >= 0.25 and t["body_frac"] >= 0.65
                       and t["body_atr"] >= 0.7 and t["bos"] == 1
                       and t["delta_disp"] >= 15 and t["delta_trig"] >= 5
                       and t["cvd_slope"] >= 0 and t["imb_trig"] >= 0.6
                       and t["rvol_trig"] >= 1.2))),
        "FVG_SWEEP": non_overlap(ft(
            lambda t: (t["session_ok"] and t["trend"] == 1 and t["rvol_disp"] >= 1.5
                       and t["gap_atr"] >= 0.15 and t["body_frac"] >= 0.6
                       and t["body_atr"] >= 0.5 and t["sweep"] == 1))),
    }
    # top-N per day selections (more than one trade per day)
    base_conf = fvg_variants["FVG_CONFLUENCE"]
    base_qual = fvg_variants["FVG_QUAL"]
    for n in (2, 3, 5):
        fvg_variants[f"FVG_CONFLUENCE_TOP{n}"] = top_n_per_day(base_conf, n)
        fvg_variants[f"FVG_QUAL_TOP{n}"] = top_n_per_day(base_qual, n)

    of_variants = {
        "OF_ABSORPTION": non_overlap(ot("ABSORPTION", lambda t: (
            t["trend"] == 1 and t["rvol"] >= 1.5 and t["delta"] >= 15))),
        "OF_ABSORPTION_STRICT": non_overlap(ot("ABSORPTION", lambda t: (
            t["trend"] == 1 and t["rvol"] >= 1.8 and t["delta"] >= 18
            and t["cvd_slope"] >= 0))),
        "OF_DELTA_BURST": non_overlap(ot("DELTA_BURST", lambda t: (
            t["trend"] == 1 and t["rvol"] >= 1.4 and t["bos"] == 1))),
        "OF_DELTA_BURST_STRICT": non_overlap(ot("DELTA_BURST", lambda t: (
            t["trend"] == 1 and t["rvol"] >= 1.8 and t["bos"] == 1
            and t["delta"] >= 15 and t["cvd_slope"] >= 0))),
        "OF_STACKED_IMB": non_overlap(ot("STACKED_IMB", lambda t: (
            t["trend"] == 1 and t["rvol"] >= 1.4 and t["delta"] >= 10))),
        "OF_STACKED_IMB_STRICT": non_overlap(ot("STACKED_IMB", lambda t: (
            t["trend"] == 1 and t["rvol"] >= 1.8 and t["delta"] >= 12
            and t["bos"] == 1 and t["cvd_slope"] >= 0))),
        "OF_CVD_DIV": non_overlap(ot("CVD_DIV", lambda t: (
            t["trend"] == 1 and t["rvol"] >= 1.2))),
        "OF_CVD_DIV_STRICT": non_overlap(ot("CVD_DIV", lambda t: (
            t["trend"] == 1 and t["rvol"] >= 1.6 and t["morning"] == 1))),
        "OF_ALL_CONFLUENCE": non_overlap([t for t in of_trades if (
            t["trend"] == 1 and t["rvol"] >= 1.6 and t["delta"] >= 12
            and t["bos"] == 1 and t["cvd_slope"] >= 0 and t["imb_frac"] >= 0.4)]),
    }
    for n in (2, 3, 5):
        of_variants[f"OF_ALL_CONFLUENCE_TOP{n}"] = top_n_per_day(
            of_variants["OF_ALL_CONFLUENCE"], n)
        of_variants[f"OF_DELTA_BURST_TOP{n}"] = top_n_per_day(
            of_variants["OF_DELTA_BURST"], n)

    results = []
    print("\n" + "=" * 110)
    for fam, variants in (("FVG", fvg_variants), ("OF", of_variants)):
        for name, trs in variants.items():
            for rr in RRS:
                ev = eval_variant(name, trs, rr, days_all, days_tr, days_oos)
                ev["family"] = fam
                results.append(ev)
                if ev.get("n", 0) == 0:
                    print(f"{name:28s} {rr}R  n=0")
                    continue
                a, tr, os_ = ev["all"], ev["train"], ev["oos"]
                exp = a.get("exp_r", 0)
                ci = a.get("exp_r_ci", [0, 0])
                print(
                    f"{name:28s} {rr}R  ALL n={a['trades']:5d} ({a['calls_per_day']:4.2f}/day, "
                    f"{ev['share_days_ge2_trades']:4.1f}% days>=2) "
                    f"WR={a['wr']:5.1f}% PF={a['pf']:4.2f} E(R)={exp:+.3f} CI[{ci[0]:+.3f},{ci[1]:+.3f}] "
                    f"| TR PF={tr.get('pf', 0):4.2f} n={tr.get('trades', 0):4d} "
                    f"| OOS PF={os_.get('pf', 0):4.2f} n={os_.get('trades', 0):4d}",
                    flush=True,
                )

    out = {
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "universe": "top-80 liquid NSE stocks (universe_filtered.json), data/ohlcv_1m_full",
        "symbols_used": used,
        "total_days": days_all,
        "train_days": days_tr,
        "oos_days": days_oos,
        "train_cutoff": TRAIN_CUTOFF,
        "cost_round_trip_pct": MIS_COST * 100,
        "exit_resolution": "1-minute bars, stop before target on ambiguous bars, EOD 15:10",
        "orderflow_proxy": "1m close-position estimator shrunk 0.5; delta_pct in [-50,+50]",
        "n_fvg_candidates": len(fvg_trades),
        "n_of_candidates": len(of_trades),
        "results": results,
    }
    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    # keep raw candidates for feature-slice analysis
    try:
        import pickle
        with open(CAND_OUT, "wb") as fh:
            pickle.dump({"fvg": fvg_trades, "of": of_trades,
                         "days_all": days_all, "days_tr": days_tr, "days_oos": days_oos}, fh)
        print(f"Candidates saved to {CAND_OUT}")
    except Exception as e:
        print("Candidate save failed:", e)
    print(f"\nWritten {OUT_PATH} ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
