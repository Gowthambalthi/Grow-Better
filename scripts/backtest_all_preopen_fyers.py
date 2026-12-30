"""
Unified Fyers Backtest of ALL Pre-Open & Opening-Gap Strategies
================================================================
Uses 100% Fyers data across 220 liquid F&O NSE symbols over 21 trading sessions
(2026-11-30 to 2026-12-29, exact Fyers 1m candles in data/fyers_30d_1m_cache.pkl
+ exact Fyers 1D warmup 2026-10-01 to 2026-12-29 cached in data/fyers_60d_1d_cache.pkl).

Friction: 0.06% Zerodha MIS round-trip (STT, brokerage, GST, exchange, stamp, slippage proxy).
Capital per trade: Rs 1,00,000.
R-multiple: R = Net PnL / Initial Cash Risk, where Initial Cash Risk = Cap * |entry - sl| / entry.
Train/IS: < 2026-12-15 (11 sessions) | OOS/Holdout: >= 2026-12-15 (10 sessions).
"""

from __future__ import annotations

import json
import math
import pickle
import statistics
import sys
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

M1_CACHE = ROOT / "data" / "fyers_30d_1m_cache.pkl"
D1_CACHE = ROOT / "data" / "fyers_60d_1d_cache.pkl"
OUT_JSON = ROOT / "data" / "backtest_all_preopen_fyers.json"

CAP = 100_000.0
MIS_COST = 0.0006
SPLIT_DATE = "2026-12-15"


def wilson_ci(wins: int, n: int, z: float = 1.96) -> List[float]:
    if n <= 0:
        return [0.0, 0.0]
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return [
        round(max(0.0, (center - half) * 100.0), 1),
        round(min(100.0, (center + half) * 100.0), 1),
    ]


def mean_ci(vals: List[float], z: float = 1.96) -> List[float]:
    n = len(vals)
    if n == 0:
        return [0.0, 0.0, 0.0]
    m = sum(vals) / n
    if n < 2:
        return [round(m, 3), round(m, 3), round(m, 3)]
    se = statistics.stdev(vals) / math.sqrt(n)
    return [round(m, 3), round(m - z * se, 3), round(m + z * se, 3)]


def load_1m_cache() -> Dict[str, pd.DataFrame]:
    with open(M1_CACHE, "rb") as f:
        return pickle.load(f)


def load_or_fetch_1d_cache(syms: List[str]) -> Dict[str, Dict[str, float]]:
    """Returns {sym: {YYYY-MM-DD: close}} from Fyers 1D candles."""
    if D1_CACHE.exists():
        print(f"Loading cached Fyers 1D warmup from {D1_CACHE}...", flush=True)
        with open(D1_CACHE, "rb") as f:
            return pickle.load(f)

    if not fyers_engine.is_connected():
        raise RuntimeError("Fyers is not connected! Login first.")

    print(f"Fetching Fyers 1D warmup (2026-10-01..2026-12-29) for {len(syms)} symbols...", flush=True)
    out: Dict[str, Dict[str, float]] = {}
    for idx, sym in enumerate(syms, 1):
        try:
            bars = fyers_engine.get_historical_candles(sym, "2026-10-01", "2026-12-29", "1D")
            if bars:
                out[sym] = {str(b["date"])[:10]: float(b["close"]) for b in bars}
        except Exception:
            pass
        if idx % 40 == 0 or idx == len(syms):
            print(f"  1D fetched {idx}/{len(syms)} (ok={len(out)})", flush=True)

    with open(D1_CACHE, "wb") as f:
        pickle.dump(out, f)
    print(f"Saved {len(out)} symbols to {D1_CACHE}", flush=True)
    return out


def sim_1m_trade(
    bars_after: List[Dict[str, Any]],
    ep: float,
    sl: float,
    tgt: Optional[float],
    side: str,
    exit_hhmm: str,
    min_rp: float = 0.002,
    max_rp: float = 0.05,
) -> Optional[Dict[str, Any]]:
    if ep <= 0 or sl <= 0:
        return None
    rp = abs(ep - sl) / ep
    if rp < min_rp or rp > max_rp:
        return None

    ex = ep
    status = f"TIME_{exit_hhmm.replace(':', '')}"
    for b in bars_after:
        if b["hhmm"] > exit_hhmm:
            break
        if side == "LONG":
            if b["l"] <= sl:
                ex = sl
                status = "SL"
                break
            if tgt is not None and b["h"] >= tgt:
                ex = tgt
                status = "TARGET"
                break
        else:
            if b["h"] >= sl:
                ex = sl
                status = "SL"
                break
            if tgt is not None and b["l"] <= tgt:
                ex = tgt
                status = "TARGET"
                break
        ex = b["c"]

    raw_ret = ((ex - ep) / ep) if side == "LONG" else ((ep - ex) / ep)
    net_ret = raw_ret - MIS_COST
    pnl = CAP * net_ret
    r_mult = net_ret / rp
    return {
        "entry": round(ep, 2),
        "sl": round(sl, 2),
        "exit": round(ex, 2),
        "status": status,
        "ret_pct": round(net_ret * 100.0, 3),
        "pnl": round(pnl, 2),
        "r_mult": round(r_mult, 4),
    }


def summarize_trades(trades: List[Dict[str, Any]], total_days: int) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {
            "n": 0, "calls_per_day": 0.0, "active_days": 0,
            "min_day": 0, "max_day": 0,
            "wins": 0, "losses": 0, "wr": 0.0, "wr_ci": [0.0, 0.0],
            "pf": 0.0, "er": 0.0, "er_ci": [0.0, 0.0],
            "net_pnl": 0.0, "net_r": 0.0, "dd_r": 0.0,
        }
    by_day = defaultdict(int)
    for t in trades:
        by_day[t["date"]] += 1
    day_counts = list(by_day.values())
    rs = [t["r_mult"] for t in trades]
    pnls = [t["pnl"] for t in trades]
    wins = sum(1 for p in pnls if p > 0)
    losses = n - wins
    gw = sum(p for p in pnls if p > 0)
    gl = abs(sum(p for p in pnls if p < 0))
    pf = round((gw / gl) if gl > 0 else (99.0 if gw > 0 else 0.0), 2)
    er, er_lo, er_hi = mean_ci(rs)
    eq = peak = dd = 0.0
    for r in rs:
        eq += r
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    return {
        "n": n,
        "calls_per_day": round(n / max(total_days, 1), 2),
        "active_days": len(day_counts),
        "min_day": min(day_counts) if day_counts else 0,
        "max_day": max(day_counts) if day_counts else 0,
        "wins": wins,
        "losses": losses,
        "wr": round(wins / n * 100.0, 1),
        "wr_ci": wilson_ci(wins, n),
        "pf": pf,
        "er": er,
        "er_ci": [er_lo, er_hi],
        "net_pnl": round(sum(pnls), 2),
        "net_r": round(sum(rs), 2),
        "dd_r": round(dd, 2),
    }


def main() -> None:
    m1_map = load_1m_cache()
    syms = sorted(m1_map.keys())
    d1_map = load_or_fetch_1d_cache(syms)

    # Determine all trading dates from 1m cache
    all_dates_set = set()
    for df in m1_map.values():
        all_dates_set.update(df.index.strftime("%Y-%m-%d").unique())
    all_dates = sorted(all_dates_set)
    train_dates = [d for d in all_dates if d < SPLIT_DATE]
    oos_dates = [d for d in all_dates if d >= SPLIT_DATE]
    print(
        f"Loaded {len(syms)} F&O symbols | {len(all_dates)} sessions "
        f"({all_dates[0]}..{all_dates[-1]}) | IS={len(train_dates)} OOS={len(oos_dates)}",
        flush=True,
    )

    trades: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    # Collect per-day gap candidates for Top-10 Pre-Open 40 rules
    pre40_candidates_by_date: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for sym in syms:
        df1 = m1_map[sym]
        if df1.empty:
            continue
        hm_arr = df1.index.strftime("%H:%M")
        df1 = df1[(hm_arr >= "09:15") & (hm_arr <= "15:29")]
        if df1.empty:
            continue

        # Build daily close series from Fyers 1D warmup
        d1_closes = d1_map.get(sym, {})
        d1_dates = sorted(d1_closes.keys())

        # Group 1m bars by date
        df1_dates = df1.index.strftime("%Y-%m-%d")
        for d in all_dates:
            sub = df1[df1_dates == d]
            if len(sub) < 25:
                continue

            # Strictly prior daily closes from Fyers 1D
            prior_dates = [pd_d for pd_d in d1_dates if pd_d < d]
            if len(prior_dates) < 2:
                continue
            prev_c = d1_closes[prior_dates[-1]]
            pprev_c = d1_closes[prior_dates[-2]]
            if prev_c <= 0 or pprev_c <= 0:
                continue
            prev_ret = (prev_c - pprev_c) / pprev_c
            ma20 = (
                float(np.mean([d1_closes[x] for x in prior_dates[-20:]]))
                if len(prior_dates) >= 20
                else None
            )
            rsi3 = None
            if len(prior_dates) >= 4:
                cls = np.array([d1_closes[x] for x in prior_dates[-4:]], dtype=float)
                diffs = np.diff(cls)
                g = float(np.sum(diffs[diffs > 0]))
                l = float(np.abs(np.sum(diffs[diffs < 0])))
                rsi3 = 100.0 if l <= 1e-9 else (100.0 - 100.0 / (1.0 + g / l))

            bars: List[Dict[str, Any]] = []
            bmap: Dict[str, Dict[str, Any]] = {}
            for ts, row in sub.iterrows():
                hhmm = ts.strftime("%H:%M")
                b = {
                    "hhmm": hhmm,
                    "o": float(row["open"]),
                    "h": float(row["high"]),
                    "l": float(row["low"]),
                    "c": float(row["close"]),
                    "v": float(row["volume"]),
                }
                bars.append(b)
                bmap[hhmm] = b

            b15 = bmap.get("09:15")
            b16 = bmap.get("09:16")
            b17 = bmap.get("09:17")
            b18 = bmap.get("09:18")
            if not (b15 and b16 and b17 and b18):
                continue

            o915 = b15["o"]
            gap = (o915 - prev_c) / prev_c
            gap_pct = gap * 100.0
            abs_gap_pct = abs(gap_pct)

            after15 = [b for b in bars if b["hhmm"] >= "09:15"]
            after16 = [b for b in bars if b["hhmm"] >= "09:17"]
            after17 = [b for b in bars if b["hhmm"] >= "09:18"]
            after18 = [b for b in bars if b["hhmm"] >= "09:19"]

            def rec(sid: str, side: str, res: Optional[Dict[str, Any]]) -> None:
                if res is not None:
                    res["date"] = d
                    res["sym"] = sym
                    res["side"] = side
                    res["gap_pct"] = round(gap_pct, 2)
                    trades[sid].append(res)

            # ---- Pre-Open 40 Top-10 candidate pool (2% <= |gap| <= 10%) ----
            if 2.0 <= abs_gap_pct <= 10.0:
                fade_side = "SHORT" if gap > 0 else "LONG"
                cont_side = "LONG" if gap > 0 else "SHORT"
                fade_sl = o915 * (1.02 if fade_side == "SHORT" else 0.98)
                cont_sl = o915 * (1.02 if cont_side == "SHORT" else 0.98)
                fade_res = sim_1m_trade(after15, o915, fade_sl, None, fade_side, "09:30")
                cont_res = sim_1m_trade(after15, o915, cont_sl, None, cont_side, "09:30")

                # 09:40 -> 09:50 continuation & mean reversion
                b39 = bmap.get("09:39")
                b40 = bmap.get("09:40")
                mr_res = mom_res = None
                mr_side = mom_side = ""
                if b39 and b40:
                    bars_0915_0939 = [b for b in bars if "09:15" <= b["hhmm"] <= "09:39"]
                    tot_v = sum(b["v"] for b in bars_0915_0939)
                    vwap = (
                        sum(((b["h"] + b["l"] + b["c"]) / 3.0) * b["v"] for b in bars_0915_0939) / tot_v
                        if tot_v > 0
                        else b39["c"]
                    )
                    move_pct = (b39["c"] - o915) / o915 * 100.0
                    after40 = [b for b in bars if b["hhmm"] >= "09:40"]
                    if abs(move_pct) >= 1.0:
                        mr_side = "SHORT" if move_pct > 0 else "LONG"
                        mr_sl = b40["o"] * (1.015 if mr_side == "SHORT" else 0.985)
                        mr_res = sim_1m_trade(after40, b40["o"], mr_sl, None, mr_side, "09:50")

                        if (move_pct >= 1.0 and b39["c"] >= vwap) or (move_pct <= -1.0 and b39["c"] <= vwap):
                            mom_side = "LONG" if move_pct > 0 else "SHORT"
                            mom_sl = b40["o"] * (0.985 if mom_side == "LONG" else 1.015)
                            mom_res = sim_1m_trade(after40, b40["o"], mom_sl, None, mom_side, "09:50")

                pre40_candidates_by_date[d].append({
                    "sym": sym,
                    "date": d,
                    "abs_gap": abs_gap_pct,
                    "gap_pct": gap_pct,
                    "c1": (gap > 0 and prev_ret >= 0.01) or (gap < 0 and prev_ret <= -0.01),
                    "c2": (ma20 is not None) and ((gap > 0 and prev_c < ma20) or (gap < 0 and prev_c > ma20)),
                    "c3": (rsi3 is not None) and ((gap > 0 and rsi3 >= 80.0) or (gap < 0 and rsi3 <= 20.0)),
                    "fade_side": fade_side,
                    "fade_res": fade_res,
                    "cont_side": cont_side,
                    "cont_res": cont_res,
                    "mr_side": mr_side,
                    "mr_res": mr_res,
                    "mom_side": mom_side,
                    "mom_res": mom_res,
                })

            # ---- Direct live rule: intraday_preopen_gap_914 (|gap| 2%-5%, Counter-MA20, 2% SL, 09:30 Exit) ----
            if ma20 is not None and 2.0 <= abs_gap_pct <= 5.0:
                if gap > 0 and o915 < ma20:
                    rec("intraday_preopen_gap_914", "SHORT", sim_1m_trade(after15, o915, o915 * 1.02, None, "SHORT", "09:30"))
                elif gap < 0 and o915 > ma20:
                    rec("intraday_preopen_gap_914", "LONG", sim_1m_trade(after15, o915, o915 * 0.98, None, "LONG", "09:30"))

            # ---- Direct live rule: intraday_fno_gapdn_bounce (gap <= -3.0%, LONG, 2.5% SL, 09:40 Exit) ----
            if gap_pct <= -3.0:
                rec("intraday_fno_gapdn_bounce", "LONG", sim_1m_trade(after15, o915, o915 * 0.975, None, "LONG", "09:40"))

            # ---- 1) GAP_CONT_SHALLOW_PB (|gap| >= 1.5%, <50% pullback, 09:17 close, 1.5R, exit 09:30) ----
            if abs_gap_pct >= 1.5:
                rng15 = max(b15["h"] - b15["l"], 1e-6)
                if gap > 0 and b17["c"] > b15["o"] and min(b16["l"], b17["l"]) >= b15["l"] + 0.5 * rng15:
                    ep = b17["c"]
                    sl = min(b15["l"], b16["l"], b17["l"])
                    rec("preopen_gap_cont_shallow_pb", "LONG", sim_1m_trade(after17, ep, sl, ep + 1.5 * (ep - sl), "LONG", "09:30", max_rp=0.03))
                elif gap < 0 and b17["c"] < b15["o"] and max(b16["h"], b17["h"]) <= b15["h"] - 0.5 * rng15:
                    ep = b17["c"]
                    sl = max(b15["h"], b16["h"], b17["h"])
                    rec("preopen_gap_cont_shallow_pb", "SHORT", sim_1m_trade(after17, ep, sl, ep - 1.5 * (sl - ep), "SHORT", "09:30", max_rp=0.03))

            # ---- 2) GAP_CONT_FVG_SPACE (|gap| >= 1.5%, unfilled FVG 09:15-09:17, 1.5R, exit 09:30) ----
            if abs_gap_pct >= 1.5:
                if gap > 0 and b17["l"] > b15["h"]:
                    ep = b17["c"]
                    sl = b15["h"]
                    rec("preopen_gap_cont_fvg_space", "LONG", sim_1m_trade(after17, ep, sl, ep + 1.5 * (ep - sl), "LONG", "09:30", max_rp=0.03))
                elif gap < 0 and b17["h"] < b15["l"]:
                    ep = b17["c"]
                    sl = b15["l"]
                    rec("preopen_gap_cont_fvg_space", "SHORT", sim_1m_trade(after17, ep, sl, ep - 1.5 * (sl - ep), "SHORT", "09:30", max_rp=0.03))

            # ---- 3) GAP_FADE_DEEP_PB (|gap| >= 2.0%, >60% retrace & reversal close through 09:15 open) ----
            if abs_gap_pct >= 2.0:
                hi3 = max(b15["h"], b16["h"], b17["h"])
                lo3 = min(b15["l"], b16["l"], b17["l"])
                rng3 = max(hi3 - lo3, 1e-6)
                if gap > 0 and b17["c"] < b15["o"] and (hi3 - b17["c"]) / rng3 >= 0.60:
                    ep = b17["c"]
                    rec("preopen_gap_fade_deep_pb", "SHORT", sim_1m_trade(after17, ep, hi3, ep - 1.5 * (hi3 - ep), "SHORT", "09:30"))
                elif gap < 0 and b17["c"] > b15["o"] and (b17["c"] - lo3) / rng3 >= 0.60:
                    ep = b17["c"]
                    rec("preopen_gap_fade_deep_pb", "LONG", sim_1m_trade(after17, ep, lo3, ep + 1.5 * (ep - lo3), "LONG", "09:30"))

            # ---- 4) RED_BAR_RECLAIM_917 (gap >= 1.5%, 09:16 red, 09:17/09:18 reclaims b16 high) ----
            if gap_pct >= 1.5 and b16["c"] < b16["o"]:
                if b17["c"] > b16["h"]:
                    ep = b17["c"]
                    sl = min(b15["l"], b16["l"], b17["l"])
                    rec("preopen_red_bar_reclaim_917", "LONG", sim_1m_trade(after17, ep, sl, ep + 1.5 * (ep - sl), "LONG", "09:30", max_rp=0.03))
                elif b18["c"] > b16["h"]:
                    ep = b18["c"]
                    sl = min(b15["l"], b16["l"], b17["l"], b18["l"])
                    rec("preopen_red_bar_reclaim_917", "LONG", sim_1m_trade(after18, ep, sl, ep + 1.5 * (ep - sl), "LONG", "09:30", max_rp=0.03))

            # ---- 5 & 6) SHAKTIPUMP Pause-Breakout (gap >= 1.5% / 3.0%, 09:15 >= +1%, 09:16 tight pause) ----
            m15_pct = (b15["c"] - b15["o"]) / b15["o"] * 100.0
            rng15 = b15["h"] - b15["l"]
            rng16 = b16["h"] - b16["l"]
            for sid, g_min in (("preopen_shakti_pause_15", 1.5), ("preopen_shakti_pause_30", 3.0)):
                if (
                    gap_pct >= g_min
                    and m15_pct >= 1.0
                    and rng15 > 0
                    and rng16 <= 0.45 * rng15
                    and b16["v"] < b15["v"]
                    and b16["l"] >= b15["l"] + 0.55 * rng15
                ):
                    trig = max(b16["h"], b15["h"])
                    sl = min(b16["l"], b15["l"] + 0.5 * rng15)
                    for ix, fb in enumerate(bars):
                        if "09:17" <= fb["hhmm"] <= "09:22" and fb["c"] > trig:
                            rec(sid, "LONG", sim_1m_trade(bars[ix + 1 :], fb["c"], sl, fb["c"] + 1.5 * (fb["c"] - sl), "LONG", "09:30"))
                            break

            # ---- 7) CYIENT Blow-Off Fade 09:16 SHORT ----
            if gap_pct >= 1.5 and m15_pct >= 2.5 and b16["c"] < b16["o"] and b16["c"] < (b15["o"] + b15["c"]) / 2.0:
                ep = b16["c"]
                sl = max(b15["h"], b16["h"])
                rec("preopen_cyient_blowoff_916", "SHORT", sim_1m_trade(after16, ep, sl, ep - 1.5 * (sl - ep), "SHORT", "09:30"))

            # ---- 8) CYIENT Blow-Off Fade 09:17 SHORT ----
            if gap_pct >= 1.5 and m15_pct >= 2.0 and b17["c"] < (b15["o"] + b15["c"]) / 2.0:
                ep = b17["c"]
                sl = max(b15["h"], b16["h"], b17["h"])
                rec("preopen_cyient_blowoff_917", "SHORT", sim_1m_trade(after17, ep, sl, ep - 1.5 * (sl - ep), "SHORT", "09:30"))

            # ---- 9) Gappey 5m ORB (1.5%-4.0% gap on 09:15-09:19, breakout by 10:15, exit 15:15) ----
            if 1.5 <= abs_gap_pct <= 4.0:
                orb_bars = [b for b in bars if "09:15" <= b["hhmm"] <= "09:19"]
                if len(orb_bars) == 5:
                    orb_h = max(b["h"] for b in orb_bars)
                    orb_l = min(b["l"] for b in orb_bars)
                    for ix, fb in enumerate(bars):
                        if fb["hhmm"] < "09:20":
                            continue
                        if fb["hhmm"] > "10:15":
                            break
                        if gap > 0 and fb["c"] > orb_h:
                            rec("intraday_gappey_5m_orb", "LONG", sim_1m_trade(bars[ix + 1 :], fb["c"], orb_l, None, "LONG", "15:15"))
                            break
                        if gap < 0 and fb["c"] < orb_l:
                            rec("intraday_gappey_5m_orb", "SHORT", sim_1m_trade(bars[ix + 1 :], fb["c"], orb_h, None, "SHORT", "15:15"))
                            break

    # ---- Apply Top-10 widest gaps per day for Pre-Open 40 rules ----
    for d, items in sorted(pre40_candidates_by_date.items()):
        top10 = sorted(items, key=lambda x: -x["abs_gap"])[:10]
        for it in top10:
            def rec_p40(sid: str, side: str, res: Optional[Dict[str, Any]]) -> None:
                if res is None:
                    return
                r_copy = dict(res)
                r_copy["date"] = it["date"]
                r_copy["sym"] = it["sym"]
                r_copy["side"] = side
                r_copy["gap_pct"] = round(it["gap_pct"], 2)
                trades[sid].append(r_copy)

            rec_p40("pre40_top10_base_fade", it["fade_side"], it["fade_res"])
            if it["c1"]:
                rec_p40("pre40_top10_c1_2day_exhaust", it["fade_side"], it["fade_res"])
            if it["c2"]:
                rec_p40("pre40_top10_c2_counter_ma20", it["fade_side"], it["fade_res"])
            if it["c3"]:
                rec_p40("pre40_top10_c3_rsi3_extreme", it["fade_side"], it["fade_res"])
            if it["abs_gap"] >= 3.5:
                rec_p40("pre40_top10_gap_gt35_fade", it["fade_side"], it["fade_res"])
                rec_p40("pre40_top10_gap_gt35_cont", it["cont_side"], it["cont_res"])
            if it["mr_res"] is not None:
                rec_p40("pre40_top10_0940_meanrev", it["mr_side"], it["mr_res"])
            if it["mom_res"] is not None:
                rec_p40("pre40_top10_0940_momentum", it["mom_side"], it["mom_res"])

    strategy_order = [
        ("pre40_top10_base_fade", "Pre-Open 40 Top-10 Fade (2-10%, 09:15->09:30)"),
        ("pre40_top10_c2_counter_ma20", "Pre-Open 40 Top-10 Counter-MA20 Fade"),
        ("pre40_top10_c1_2day_exhaust", "Pre-Open 40 Top-10 2-Day Exhaustion Fade"),
        ("pre40_top10_c3_rsi3_extreme", "Pre-Open 40 Top-10 RSI(3) Extreme Fade"),
        ("pre40_top10_gap_gt35_fade", "Pre-Open 40 Top-10 Gap >=3.5% Fade"),
        ("pre40_top10_gap_gt35_cont", "Pre-Open 40 Top-10 Gap >=3.5% Cont"),
        ("pre40_top10_0940_meanrev", "Pre-Open 40 Top-10 09:40->09:50 MeanRev"),
        ("pre40_top10_0940_momentum", "Pre-Open 40 Top-10 09:40->09:50 Momentum"),
        ("intraday_preopen_gap_914", "Live 9:14 Gap Counter-MA20 (2-5%)"),
        ("intraday_fno_gapdn_bounce", "Live F&O Gap-Down Bounce (<=-3%, ->09:40)"),
        ("preopen_gap_cont_shallow_pb", "Gap Cont Shallow PB (09:17, 1.5R)"),
        ("preopen_gap_cont_fvg_space", "Gap Cont FVG Space (09:17, 1.5R)"),
        ("preopen_gap_fade_deep_pb", "Gap Fade Deep PB (09:17, 1.5R)"),
        ("preopen_red_bar_reclaim_917", "Red Bar Reclaim 09:17/18 (1.5R)"),
        ("preopen_shakti_pause_15", "SHAKTI Pause-Breakout >=1.5% (LONG)"),
        ("preopen_shakti_pause_30", "SHAKTI Pause-Breakout >=3.0% (LONG)"),
        ("preopen_cyient_blowoff_916", "CYIENT Blow-Off Fade 09:16 (SHORT)"),
        ("preopen_cyient_blowoff_917", "CYIENT Blow-Off Fade 09:17 (SHORT)"),
        ("intraday_gappey_5m_orb", "Gappey 5m ORB (1.5-4.0%, ->15:15)"),
    ]

    summary: Dict[str, Any] = {}
    print("\n" + "=" * 124)
    print(f"{'Strategy':<30} {'N':>4} {'Calls/D':>7} {'Min-Max':>7} {'WR% (95% CI)':>18} {'PF':>5} {'E(R)':>7} {'Net PnL':>11} | {'IS PF':>5} {'OOS PF':>6} {'OOS N':>5}")
    print("-" * 124)

    for sid, label in strategy_order:
        t_all = sorted(trades.get(sid, []), key=lambda x: (x["date"], x["sym"]))
        t_is = [t for t in t_all if t["date"] < SPLIT_DATE]
        t_oos = [t for t in t_all if t["date"] >= SPLIT_DATE]
        s_all = summarize_trades(t_all, len(all_dates))
        s_is = summarize_trades(t_is, len(train_dates))
        s_oos = summarize_trades(t_oos, len(oos_dates))
        summary[sid] = {"label": label, "all": s_all, "is": s_is, "oos": s_oos}
        mm = f"{s_all['min_day']}-{s_all['max_day']}" if s_all["n"] > 0 else "0-0"
        ci = f"{s_all['wr']:4.1f}% [{s_all['wr_ci'][0]:4.1f},{s_all['wr_ci'][1]:4.1f}]"
        print(
            f"{sid:<30} {s_all['n']:>4} {s_all['calls_per_day']:>7.2f} {mm:>7} "
            f"{ci:>18} {s_all['pf']:>5.2f} {s_all['er']:>+7.3f} {s_all['net_pnl']:>+11,.0f} | "
            f"{s_is['pf']:>5.2f} {s_oos['pf']:>6.2f} {s_oos['n']:>5}"
        )

    print("=" * 124)

    payload = {
        "source": "Fyers API v3 (100% Fyers 1m + 1D warmup)",
        "universe": "220 liquid F&O NSE equities",
        "from_date": all_dates[0],
        "to_date": all_dates[-1],
        "sessions": len(all_dates),
        "split_date_oos": SPLIT_DATE,
        "is_sessions": len(train_dates),
        "oos_sessions": len(oos_dates),
        "friction_pct": MIS_COST * 100.0,
        "capital_per_trade": CAP,
        "r_definition": "R = Net PnL / (Capital * |entry - sl| / entry)",
        "summary": summary,
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"\nSaved full results to {OUT_JSON}", flush=True)


if __name__ == "__main__":
    main()
