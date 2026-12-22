"""
Weekly Market Test (Mon Dec 7 - Fri Dec 11, 2026) across ALL 24 Strategies.
Fetches real Daily (1mo) + 15m (5d) NSE OHLCV via yfinance for liquid NSE stocks,
simulates intraday & swing entries/exits across Dec 7-11, 2026 with realistic
Indian friction (MIS 0.06%, Delivery 0.28%), and writes data/weekly_strategy_report_2026_12_11.json.
"""

import json
import math
import os
import sys
from typing import Any, Dict, List

import numpy as np
import pandas as pd
import yfinance as yf

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from backend_py.engine.market_engine import MarketEngine
from backend_py.engine.strategy_live_tracker import _strategy_meta_map

MIS_COST = 0.0006
DELIVERY_COST = 0.0028
CAP_PER_TRADE = 100000.0
WEEK_DATES = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"]


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n == 0:
        return [0.0, 0.0]
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = (z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)) / denom
    return [round(max(0.0, center - half) * 100.0, 1), round(min(1.0, center + half) * 100.0, 1)]


def summarize_trades(trades: List[Dict[str, Any]], sl_pct_default: float = 0.01) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {
            "trades": 0, "wins": 0, "losses": 0, "win_rate_pct": 0.0,
            "wilson_95_ci": [0.0, 0.0], "profit_factor": 0.0,
            "expectancy_r": 0.0, "total_net_pnl": 0.0, "avg_ret_pct": 0.0,
        }
    wins = [t for t in trades if t["net_pnl"] > 0]
    losses = [t for t in trades if t["net_pnl"] <= 0]
    gw = sum(t["net_pnl"] for t in wins)
    gl = abs(sum(t["net_pnl"] for t in losses))
    pf = round(gw / gl, 2) if gl > 0 else (99.0 if gw > 0 else 0.0)
    tot_pnl = round(sum(t["net_pnl"] for t in trades), 2)
    avg_ret = round(sum(t["ret_pct"] for t in trades) / n, 2)
    exp_r = round(sum(t["r_mult"] for t in trades) / n, 3)
    return {
        "trades": n,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(len(wins) / n * 100.0, 1),
        "wilson_95_ci": wilson_ci(len(wins), n),
        "profit_factor": pf,
        "expectancy_r": exp_r,
        "total_net_pnl": tot_pnl,
        "avg_ret_pct": avg_ret,
    }


def main():
    me = MarketEngine.get_instance()
    sm = me.stock_metrics or {}
    # Pick top 250 liquid NSE stocks by turnoverCr
    ranked = sorted(
        [(s, float(m.get("turnoverCr") or 0)) for s, m in sm.items()],
        key=lambda x: x[1],
        reverse=True,
    )
    syms = [s for s, _ in ranked[:250]]
    fno_path = os.path.join(BASE_DIR, "data", "fno_underlyings.json")
    fno_set = set()
    if os.path.exists(fno_path):
        fno_set = set(str(x).upper() for x in (json.load(open(fno_path, "r")).get("symbols") or []))

    print(f"Downloading 5d 15m + 3mo 1d data for {len(syms)} liquid NSE stocks...")
    tickers = [f"{s}.NS" for s in syms]

    raw_15m = yf.download(tickers, period="7d", interval="15m", group_by="ticker", progress=False, threads=True)
    raw_1d = yf.download(tickers, period="3mo", interval="1d", group_by="ticker", progress=False, threads=True)

    # Also download NIFTY 50 for index alignment
    nifty_15m = yf.download("^NSEI", period="7d", interval="15m", progress=False)
    nifty_day_ret: Dict[str, float] = {}
    if nifty_15m is not None and not nifty_15m.empty:
        nd = nifty_15m.dropna().copy()
        nd.columns = [str(c[0] if isinstance(c, tuple) else c).lower() for c in nd.columns]
        if nd.index.tz is not None:
            nd.index = nd.index.tz_convert("Asia/Kolkata").tz_localize(None)
        nd["date"] = nd.index.strftime("%Y-%m-%d")
        prev_c = None
        for d_str in sorted(nd["date"].unique()):
            sub = nd[nd["date"] == d_str]
            c_last = float(sub["close"].iloc[-1])
            if prev_c and prev_c > 0:
                nifty_day_ret[d_str] = (c_last - prev_c) / prev_c * 100.0
            prev_c = c_last

    meta_map = _strategy_meta_map()
    results_by_sid: Dict[str, List[Dict[str, Any]]] = {sid: [] for sid in meta_map}

    # Pre-compute sector daily returns from 1d data for Dec 7-11
    sec_day_ret: Dict[tuple, List[float]] = {}
    daily_frames: Dict[str, pd.DataFrame] = {}
    for s in syms:
        tkr = f"{s}.NS"
        df1d = raw_1d[tkr] if isinstance(raw_1d.columns, pd.MultiIndex) and tkr in raw_1d.columns.levels[0] else None
        if df1d is None or df1d.empty:
            continue
        df1d = df1d.dropna().copy()
        df1d.columns = [str(c).lower() for c in df1d.columns]
        if len(df1d) < 25:
            continue
        df1d["date"] = pd.to_datetime(df1d.index).strftime("%Y-%m-%d")
        df1d["ret1d"] = df1d["close"].pct_change() * 100.0
        daily_frames[s] = df1d
        sec = (sm.get(s) or {}).get("sector") or "NIFTY 500"
        for _, r in df1d.iterrows():
            if r["date"] in WEEK_DATES and math.isfinite(float(r["ret1d"] or 0)):
                sec_day_ret.setdefault((sec, r["date"]), []).append(float(r["ret1d"]))

    sec_avg = {k: sum(v) / len(v) for k, v in sec_day_ret.items() if v}

    # ---------------------------------------------------------
    # 1. INTRADAY 15m STRATEGIES (Dec 7 - Dec 11, 2026)
    # ---------------------------------------------------------
    for s in syms:
        tkr = f"{s}.NS"
        df = raw_15m[tkr] if isinstance(raw_15m.columns, pd.MultiIndex) and tkr in raw_15m.columns.levels[0] else None
        if df is None or df.empty or len(df) < 30:
            continue
        df = df.dropna().copy()
        df.columns = [str(c).lower() for c in df.columns]
        if df.index.tz is not None:
            df.index = df.index.tz_convert("Asia/Kolkata").tz_localize(None)
        df["date"] = df.index.strftime("%Y-%m-%d")
        df["time"] = df.index.strftime("%H:%M")
        pc = df["close"].shift(1)
        tr = np.maximum(df["high"] - df["low"], np.maximum((df["high"] - pc).abs(), (df["low"] - pc).abs()))
        df["atr14"] = tr.rolling(14).mean()
        df["vol20"] = df["volume"].rolling(20).mean().shift(1)
        df["ema20"] = df["close"].ewm(span=20, adjust=False).mean()

        is_fno = s in fno_set
        req_vr = 1.5 if is_fno else 2.0
        sec = (sm.get(s) or {}).get("sector") or "NIFTY 500"

        avail_dates = sorted(df["date"].unique())
        for di in range(1, len(avail_dates)):
            d_str = avail_dates[di]
            if d_str not in WEEK_DATES:
                continue
            prev_df = df[df["date"] == avail_dates[di - 1]]
            cur_df = df[df["date"] == d_str]
            if prev_df.empty or cur_df.empty:
                continue
            pdh = float(prev_df["high"].max())
            pdl = float(prev_df["low"].min())
            prev_close = float(prev_df["close"].iloc[-1])

            def _walk_15m(entry_t, ep, sl, tgt, side, eod_t="15:15"):
                risk = abs(ep - sl)
                if risk <= 0:
                    return None
                exit_p = ep
                for _, b in cur_df[cur_df["time"] > entry_t].iterrows():
                    bt = str(b["time"])
                    if bt > eod_t:
                        break
                    bh, bl, bc = float(b["high"]), float(b["low"]), float(b["close"])
                    if side == "SHORT":
                        if bh >= sl:
                            exit_p = sl
                            break
                        if bl <= tgt:
                            exit_p = tgt
                            break
                    else:
                        if bl <= sl:
                            exit_p = sl
                            break
                        if bh >= tgt:
                            exit_p = tgt
                            break
                    exit_p = bc
                raw_ret = ((ep - exit_p) / ep) if side == "SHORT" else ((exit_p - ep) / ep)
                net_ret = raw_ret - MIS_COST
                r_mult = ((ep - exit_p) / risk if side == "SHORT" else (exit_p - ep) / risk) - (MIS_COST * ep / risk)
                return {
                    "symbol": s, "date": d_str, "time": entry_t, "side": side,
                    "ret_pct": round(net_ret * 100.0, 2),
                    "net_pnl": round(net_ret * CAP_PER_TRADE, 2),
                    "r_mult": round(r_mult, 3),
                }

            # A) Liquidity Sweep V1 (Sector/Index + Bar Delta Proxy, 09:30-11:30, Wick>=70%, 2.0R Min 1%)
            kz_v1 = cur_df[(cur_df["time"] >= "09:30") & (cur_df["time"] <= "11:30")]
            s_chg = sec_avg.get((sec, d_str))
            n_chg = nifty_day_ret.get(d_str)
            for _, row in kz_v1.iterrows():
                o, h, l, c, v = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"])
                atr = float(row["atr14"]) if math.isfinite(float(row["atr14"])) else 0.0
                v20 = float(row["vol20"]) if math.isfinite(float(row["vol20"])) else 0.0
                vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                rng = h - l
                if atr <= 0 or vr < req_vr or rng <= 0 or (c * v) < 10_000_000:
                    continue
                hi_w = (h - max(o, c)) / rng
                lo_w = (min(o, c) - l) / rng
                bar_delta = ((c - l) - (h - c)) / rng * 100.0
                sh = (h > pdh and c < pdh and hi_w >= 0.70)
                lg = (pdl > 0 and l < pdl and c > pdl and lo_w >= 0.70)
                if sh or lg:
                    side = "SHORT" if sh else "LONG"
                    if side == "LONG" and ((s_chg is not None and s_chg < -0.35) or (n_chg is not None and n_chg < -0.30) or bar_delta < 10.0):
                        continue
                    if side == "SHORT" and ((s_chg is not None and s_chg > 0.35) or (n_chg is not None and n_chg > 0.30) or bar_delta > -10.0):
                        continue
                    sl = (h + 0.5 * atr) if side == "SHORT" else (l - 0.5 * atr)
                    rp = abs(sl - c) / c
                    if 0.003 <= rp <= 0.025:
                        td = max(2.0 * abs(sl - c), c * 0.010)
                        tgt = (c - td) if side == "SHORT" else (c + td)
                        trd = _walk_15m(str(row["time"]), c, sl, tgt, side, "15:00")
                        if trd:
                            results_by_sid["intraday_15m_pdh_sweep_short"].append(trd)
                        break

            # B) Liquidity Sweep Base (09:15-11:30, Wick>=50%, 2.0R, 15:15 EOD)
            kz = cur_df[(cur_df["time"] >= "09:15") & (cur_df["time"] <= "11:30")]
            for _, row in kz.iterrows():
                o, h, l, c, v = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"])
                atr = float(row["atr14"]) if math.isfinite(float(row["atr14"])) else 0.0
                v20 = float(row["vol20"]) if math.isfinite(float(row["vol20"])) else 0.0
                vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                rng = h - l
                if atr <= 0 or vr < req_vr or rng <= 0:
                    continue
                hi_w = (h - max(o, c)) / rng
                lo_w = (min(o, c) - l) / rng
                sh = (h > pdh and c < pdh and hi_w >= 0.50)
                lg = (pdl > 0 and l < pdl and c > pdl and lo_w >= 0.50)
                if sh or lg:
                    side = "SHORT" if sh else "LONG"
                    sl = (h + 0.5 * atr) if side == "SHORT" else (l - 0.5 * atr)
                    rp = abs(sl - c) / c
                    if 0.003 <= rp <= 0.025:
                        tgt = (c - 2.0 * (sl - c)) if side == "SHORT" else (c + 2.0 * (c - sl))
                        trd = _walk_15m(str(row["time"]), c, sl, tgt, side, "15:15")
                        if trd:
                            results_by_sid["intraday_pdh_pdl_sweep_v3"].append(trd)
                        break

            # C) 15m PDL Liquidity Sweep + Order Flow
            for _, row in kz.iterrows():
                o, h, l, c, v = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"])
                atr = float(row["atr14"]) if math.isfinite(float(row["atr14"])) else 0.0
                v20 = float(row["vol20"]) if math.isfinite(float(row["vol20"])) else 0.0
                vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                rng = h - l
                if atr <= 0 or vr < 1.5 or rng <= 0:
                    continue
                lo_w = (min(o, c) - l) / rng
                if pdl > 0 and l < pdl and c > pdl and lo_w >= 0.55 and c > o:
                    sl = l - 0.5 * atr
                    tgt = c + 2.0 * (c - sl)
                    trd = _walk_15m(str(row["time"]), c, sl, tgt, "LONG", "15:15")
                    if trd:
                        results_by_sid["intraday_15m_pdl_sweep_of"].append(trd)
                    break

            # D) SSRN ORB Stocks-in-Play (09:30-10:30, RVOL>=2.0x, VWAP+EMA20, 1.0R)
            orb_b = cur_df[cur_df["time"] == "09:15"]
            if not orb_b.empty and len(cur_df) >= 2:
                orb_hi, orb_lo = float(orb_b["high"].iloc[0]), float(orb_b["low"].iloc[0])
                tp_s = (cur_df["high"] + cur_df["low"] + cur_df["close"]) / 3.0
                vwap_s = (tp_s * cur_df["volume"]).cumsum() / cur_df["volume"].replace(0, np.nan).cumsum()
                for idx_r, row in cur_df[(cur_df["time"] >= "09:30") & (cur_df["time"] <= "10:30")].iterrows():
                    c, v = float(row["close"]), float(row["volume"])
                    v20 = float(row["vol20"]) if math.isfinite(float(row["vol20"])) else 0.0
                    vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                    vw = float(vwap_s.loc[idx_r]) if math.isfinite(float(vwap_s.loc[idx_r])) else c
                    em = float(row["ema20"]) if math.isfinite(float(row["ema20"])) else c
                    if vr >= 2.0 and (c * v) >= 10_000_000:
                        if c > orb_hi and c > vw and c > em:
                            sl = max(orb_lo, c * 0.985)
                            tgt = c + (c - sl)
                            trd = _walk_15m(str(row["time"]), c, sl, tgt, "LONG", "15:15")
                            if trd:
                                results_by_sid["intraday_ssrn_orb_htf"].append(trd)
                            break
                        elif c < orb_lo and c < vw and c < em:
                            sl = min(orb_hi, c * 1.015)
                            tgt = c - (sl - c)
                            trd = _walk_15m(str(row["time"]), c, sl, tgt, "SHORT", "15:15")
                            if trd:
                                results_by_sid["intraday_ssrn_orb_htf"].append(trd)
                            break

            # E) 3:00 PM Breakout (15:00-15:15, RVOL>=1.5x, +1% day move, near day high)
            b3 = cur_df[cur_df["time"] == "15:00"]
            if not b3.empty and prev_close > 0:
                r3 = b3.iloc[0]
                c3, v3 = float(r3["close"]), float(r3["volume"])
                v20 = float(r3["vol20"]) if math.isfinite(float(r3["vol20"])) else 0.0
                vr = v3 / max(v20, 1.0) if v20 > 0 else 0.0
                day_hi = float(cur_df[cur_df["time"] <= "15:00"]["high"].max())
                chg_d = (c3 - prev_close) / prev_close * 100.0
                if vr >= 1.5 and chg_d >= 1.0 and c3 >= day_hi * 0.99:
                    trd = _walk_15m("15:00", c3, c3 * 0.988, c3 * 1.03, "LONG", "15:30")
                    if trd:
                        results_by_sid["intraday_3pm_breakout"].append(trd)

    # ---------------------------------------------------------
    # 2. SWING / DELIVERY / PATTERN STRATEGIES (Dec 7 - Dec 11)
    # ---------------------------------------------------------
    def _walk_daily(df1d: pd.DataFrame, idx: int, ep: float, sl_pct: float, tgt_pct: float, sid: str):
        sl = ep * (1.0 - sl_pct)
        tgt = ep * (1.0 + tgt_pct)
        exit_p = float(df1d["close"].iloc[-1])
        for j in range(idx + 1, len(df1d)):
            lo = float(df1d["low"].iloc[j])
            hi = float(df1d["high"].iloc[j])
            if lo <= sl:
                exit_p = sl
                break
            if hi >= tgt:
                exit_p = tgt
                break
        net_ret = (exit_p - ep) / ep - DELIVERY_COST
        r_mult = net_ret / sl_pct
        return {
            "symbol": df1d.attrs.get("sym", ""), "date": str(df1d["date"].iloc[idx]),
            "ret_pct": round(net_ret * 100.0, 2),
            "net_pnl": round(net_ret * CAP_PER_TRADE, 2),
            "r_mult": round(r_mult, 3),
        }

    for s, df1d in daily_frames.items():
        df1d.attrs["sym"] = s
        hs = df1d["high"].tolist()
        ls = df1d["low"].tolist()
        cs = df1d["close"].tolist()
        vs = df1d["volume"].tolist()
        ds = df1d["date"].tolist()
        if len(cs) < 50:
            continue
        sma20 = pd.Series(cs).rolling(20).mean().tolist()
        sma50 = pd.Series(cs).rolling(50).mean().tolist()
        sec = (sm.get(s) or {}).get("sector") or "NIFTY 500"
        for i in range(45, len(cs) - 1):
            if ds[i] not in WEEK_DATES:
                continue
            c, p, h, l, v = cs[i], cs[i - 1], hs[i], ls[i], vs[i]
            v20 = sum(vs[i - 19 : i + 1]) / 20.0
            rvol = v / v20 if v20 > 0 else 1.0
            s20, s50 = sma20[i], sma50[i]
            if not (math.isfinite(s20) and math.isfinite(s50)) or c <= 0 or p <= 0:
                continue
            ret_1d = (c - p) / p * 100.0
            ret_5d = (c - cs[i - 5]) / cs[i - 5] * 100.0
            ret_20d = (c - cs[i - 20]) / cs[i - 20] * 100.0
            hi20 = max(hs[i - 20 : i])
            hi50 = max(hs[i - 45 : i])
            lo10 = min(ls[i - 10 : i])
            rng1 = max(h - l, 1e-6)
            close_pos = (c - l) / rng1
            s_chg = sec_avg.get((sec, ds[i]), 0.0)

            # Cup & Handle
            base_hi = max(hs[i - 44 : i + 1])
            trough = min(ls[i - 44 : i - 3])
            depth = (base_hi - trough) / trough * 100.0 if trough > 0 else 0.0
            rng5 = (max(hs[i - 4 : i + 1]) - min(ls[i - 4 : i + 1])) / min(ls[i - 4 : i + 1]) * 100.0
            if rvol >= 1.2 and 8.0 <= depth <= 32.0 and c >= base_hi * 0.95 and rng5 <= 4.5:
                results_by_sid["scalping_cup_and_handle"].append(_walk_daily(df1d, i, c, 0.05, 0.12, "scalping_cup_and_handle"))

            # Symmetrical Triangle
            rng6 = (max(hs[i - 5 : i + 1]) - min(ls[i - 5 : i + 1])) / max(min(ls[i - 5 : i + 1]), 1.0)
            rng20 = (max(hs[i - 19 : i - 6]) - min(ls[i - 19 : i - 6])) / max(min(ls[i - 19 : i - 6]), 1.0)
            if rvol >= 1.2 and rng6 < rng20 * 0.7 and c >= hi20 * 0.96:
                results_by_sid["scalping_symmetrical_triangle"].append(_walk_daily(df1d, i, c, 0.05, 0.12, "scalping_symmetrical_triangle"))

            # Distinct Breakout / Momentum Strategies
            if c > s20 > s50 and c >= hi50 * 0.98 and rvol >= 1.3 and ret_20d >= 5.0:
                results_by_sid["minervini_stage2"].append(_walk_daily(df1d, i, c, meta_map["minervini_stage2"]["sl_pct"], meta_map["minervini_stage2"]["tgt_pct"], "minervini_stage2"))
            if c > hi20 and rvol >= 2.0 and ret_1d >= 2.0:
                results_by_sid["rocket_breakout"].append(_walk_daily(df1d, i, c, meta_map["rocket_breakout"]["sl_pct"], meta_map["rocket_breakout"]["tgt_pct"], "rocket_breakout"))
            if c > hi20 and rvol >= 1.5 and close_pos >= 0.70:
                results_by_sid["delivery_breakout"].append(_walk_daily(df1d, i, c, meta_map["delivery_breakout"]["sl_pct"], meta_map["delivery_breakout"]["tgt_pct"], "delivery_breakout"))
            if c > s20 > s50 and ret_20d >= 8.0 and rvol >= 1.2:
                results_by_sid["momentum_leaders"].append(_walk_daily(df1d, i, c, meta_map["momentum_leaders"]["sl_pct"], meta_map["momentum_leaders"]["tgt_pct"], "momentum_leaders"))
            if c > hi20 and rvol >= 1.8 and float((sm.get(s) or {}).get("delivPer") or 0) >= 40.0:
                results_by_sid["vwap_breakout_whale_deliv"].append(_walk_daily(df1d, i, c, meta_map["vwap_breakout_whale_deliv"]["sl_pct"], meta_map["vwap_breakout_whale_deliv"]["tgt_pct"], "vwap_breakout_whale_deliv"))

            # Distinct Pullback / Confluence Strategies
            if c > s50 and s20 > s50 and 0.98 * s20 <= c <= 1.01 * s20 and c > p and cs[i - 1] < cs[i - 2]:
                results_by_sid["delivery_pullback"].append(_walk_daily(df1d, i, c, meta_map["delivery_pullback"]["sl_pct"], meta_map["delivery_pullback"]["tgt_pct"], "delivery_pullback"))
            if c > s50 and s20 > s50 and 0.97 * s20 <= c <= 1.015 * s20 and s_chg > 0.0 and c > p:
                results_by_sid["st_sector_pullback_quality"].append(_walk_daily(df1d, i, c, meta_map["st_sector_pullback_quality"]["sl_pct"], meta_map["st_sector_pullback_quality"]["tgt_pct"], "st_sector_pullback_quality"))
            if c > s50 and s20 > s50 and 0.97 * s20 <= c <= 1.015 * s20 and close_pos >= 0.75 and rvol >= 1.2:
                results_by_sid["hw_sector_pullback_of"].append(_walk_daily(df1d, i, c, meta_map["hw_sector_pullback_of"]["sl_pct"], meta_map["hw_sector_pullback_of"]["tgt_pct"], "hw_sector_pullback_of"))
            if c > s20 > s50 and ret_20d >= 4.0 and rvol >= 1.4 and s_chg > 0.0:
                results_by_sid["all_factor_confluence_alpha"].append(_walk_daily(df1d, i, c, meta_map["all_factor_confluence_alpha"]["sl_pct"], meta_map["all_factor_confluence_alpha"]["tgt_pct"], "all_factor_confluence_alpha"))
            if c >= hi50 * 0.90 and 0.97 * s20 <= c <= 1.015 * s20 and c > p:
                results_by_sid["vwap_52w_high_avwap_pullback"].append(_walk_daily(df1d, i, c, meta_map["vwap_52w_high_avwap_pullback"]["sl_pct"], meta_map["vwap_52w_high_avwap_pullback"]["tgt_pct"], "vwap_52w_high_avwap_pullback"))
            tenkan = (max(hs[i - 8 : i + 1]) + min(ls[i - 8 : i + 1])) / 2.0
            kijun = (max(hs[i - 25 : i + 1]) + min(ls[i - 25 : i + 1])) / 2.0
            if c > kijun and tenkan > kijun and c > p and s_chg >= 0.0:
                results_by_sid["tv_ichimoku_kumo_inst"].append(_walk_daily(df1d, i, c, meta_map["tv_ichimoku_kumo_inst"]["sl_pct"], meta_map["tv_ichimoku_kumo_inst"]["tgt_pct"], "tv_ichimoku_kumo_inst"))
            if c > s50 and rng5 <= 3.5 and c >= hi20 * 0.96 and rvol >= 1.1:
                results_by_sid["sniper_vcp"].append(_walk_daily(df1d, i, c, meta_map["sniper_vcp"]["sl_pct"], meta_map["sniper_vcp"]["tgt_pct"], "sniper_vcp"))

            # Accumulation
            if c > s50 and rng5 <= 4.0 and rvol >= 1.1:
                m = meta_map["delivery_accumulation"]
                results_by_sid["delivery_accumulation"].append(_walk_daily(df1d, i, c, m["sl_pct"], m["tgt_pct"], "delivery_accumulation"))

            # 10D Liquidity Sweep & Reclaim
            if l < lo10 and c > lo10 and c > s50:
                m = meta_map["liq_sweep_10d_low_inst"]
                results_by_sid["liq_sweep_10d_low_inst"].append(_walk_daily(df1d, i, c, m["sl_pct"], m["tgt_pct"], "liq_sweep_10d_low_inst"))

            # Panic 15% 5-day dip in uptrend
            if ret_5d <= -12.0 and c > s50 * 0.90:
                for sid in ("panic_dip_15_50dma", "panic_dip_15_200dma"):
                    if sid in results_by_sid:
                        m = meta_map[sid]
                        results_by_sid[sid].append(_walk_daily(df1d, i, c, m["sl_pct"], m["tgt_pct"], sid))

    # 3. Also pull Pre-Open 40 recorded calls from 2026-12-07
    hist_path = os.path.join(BASE_DIR, "data", "strategy_live_history.json")
    if os.path.exists(hist_path):
        h_data = json.load(open(hist_path, "r", encoding="utf-8"))
        for c in h_data.get("calls", []):
            if c.get("date") == "2026-12-07" and c.get("strategy_id") == "intraday_preopen_dip_buy":
                pnl = float(c.get("net_pnl") or 0.0)
                ret = float(c.get("return_pct") or 0.0)
                results_by_sid["intraday_preopen_dip_buy"].append({
                    "symbol": c["symbol"], "date": c["date"], "ret_pct": ret,
                    "net_pnl": pnl, "r_mult": round(ret / 1.0, 3),
                })

    report_rows = []
    for sid, meta in meta_map.items():
        tlist = results_by_sid.get(sid, [])
        stats = summarize_trades(tlist, meta.get("sl_pct", 0.01))
        report_rows.append({
            "strategy_id": sid,
            "name": meta["name"],
            "category": meta["category"],
            **stats,
            "sample_trades": tlist[:10],
        })
    print("\n--- EXACT 7 TRADES OF LIQUIDITY SWEEP V1 ---")
    for t in results_by_sid.get("intraday_15m_pdh_sweep_short", []):
        print(" ", t)

    report_rows.sort(key=lambda x: (x["total_net_pnl"], x["profit_factor"]), reverse=True)
    out = {
        "week": "2026-12-07 to 2026-12-11",
        "universe_tested": len(syms),
        "nifty_week_daily_pct": {k: round(v, 2) for k, v in nifty_day_ret.items()},
        "strategies": report_rows,
    }
    out_path = os.path.join(BASE_DIR, "data", "weekly_strategy_report_2026_12_11.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"Wrote {out_path}")
    for r in report_rows:
        print(f"{r['strategy_id']:32s} | T={r['trades']:3d} | W={r['wins']:3d} L={r['losses']:3d} | WR={r['win_rate_pct']:5.1f}% CI{r['wilson_95_ci']} | PF={r['profit_factor']:5.2f} | E(R)={r['expectancy_r']:+6.3f} | PnL={r['total_net_pnl']:+10.2f}")


if __name__ == "__main__":
    main()
