"""
Backtest TraderLibrary.forum non-sweep setups & experiments on full NSE universe.

Strategies (directly adapted from #lab presets & remaining 4 experiments):
- NS1: Relative momentum vs NIFTYBEES (>1.05x 20d growth factor, positive ret, 2*ATR stop, 7d hold)
       + Control (positive 20d ret only) + Top-5/week calibrated version
- NS2: Trend pullback (3R target, rising EMA ribbon, dip to EMA20 + turn up) + Calibrated 5/wk
- NS3: Support bounce (2R target, 2+ touches near 30d low zone, bullish close) + Calibrated 5/wk
- NS4: Range fade long (2R target, flat EMA50, bottom 20% of 30d range) + Calibrated 5/wk
- NS5: Rolling 20d VWAP reclaim (1.5R, 3 closes below then reclaim) + Control (any cross)

Honors all GEMINI.md rules:
- Full universe: data/universe_filtered.json -> data/ohlcv_3y/
- Friction: 0.28% round-trip Zerodha/NSE delivery cost
- Strict Train (<= 2025-06-30) / Holdout (> 2025-06-30) split
- Next-bar open entry; stop checked before target on same-bar ambiguity
- 95% Wilson CI on WR, 95% CI on E(R), Profit Factor, Calls/Week
"""

import datetime as dt
import json
import math
import os
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np

UNIVERSE_PATH = "data/universe_filtered.json"
OHLCV_DIR = "data/ohlcv_3y"
BENCH_PATH = "data/ohlcv_3y/NIFTYBEES.json"
OUT_PATH = "data/backtest_traderlibrary_non_sweep.json"

ROUND_TRIP_COST = 0.0028  # 0.28% Zerodha/NSE delivery cost
TRAIN_END = "2025-06-30"


@dataclass
class Trade:
    symbol: str
    strategy: str
    signal_date: str
    entry_date: str
    exit_date: str
    entry: float
    stop: float
    target: Optional[float]
    exit_price: float
    exit_reason: str
    bars_held: int
    net_ret_pct: float
    r_mult: float
    score: float = 0.0


def wilson_ci(wins: int, n: int, z: float = 1.959964) -> Tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / denom
    return (max(0.0, center - half) * 100.0, min(1.0, center + half) * 100.0)


def mean_ci(vals: List[float], z: float = 1.959964) -> Tuple[float, float, float]:
    n = len(vals)
    if n == 0:
        return (0.0, 0.0, 0.0)
    arr = np.array(vals, dtype=float)
    m = float(np.mean(arr))
    if n < 2:
        return (m, m, m)
    se = float(np.std(arr, ddof=1)) / math.sqrt(n)
    return (m, m - z * se, m + z * se)


def compute_wilder_atr(h: np.ndarray, l: np.ndarray, c: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(c)
    tr = np.zeros(n, dtype=float)
    atr = np.full(n, np.nan, dtype=float)
    if n < period + 1:
        return atr
    tr[0] = h[0] - l[0]
    for i in range(1, n):
        tr[i] = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
    atr[period - 1] = np.mean(tr[:period])
    for i in range(period, n):
        atr[i] = (atr[i - 1] * (period - 1) + tr[i]) / period
    return atr


def compute_ema(vals: np.ndarray, period: int) -> np.ndarray:
    n = len(vals)
    ema = np.full(n, np.nan, dtype=float)
    if n < period:
        return ema
    k = 2.0 / (period + 1.0)
    ema[period - 1] = np.mean(vals[:period])
    for i in range(period, n):
        ema[i] = vals[i] * k + ema[i - 1] * (1.0 - k)
    return ema


def compute_rolling_vwap(h: np.ndarray, l: np.ndarray, c: np.ndarray, v: np.ndarray, win: int = 20) -> np.ndarray:
    tp = (h + l + c) / 3.0
    tpv = tp * v
    n = len(c)
    out = np.full(n, np.nan, dtype=float)
    cs_tpv = np.concatenate(([0.0], np.cumsum(tpv)))
    cs_v = np.concatenate(([0.0], np.cumsum(v)))
    for i in range(win - 1, n):
        dv = cs_v[i + 1] - cs_v[i + 1 - win]
        if dv > 0:
            out[i] = (cs_tpv[i + 1] - cs_tpv[i + 1 - win]) / dv
    return out


def iso_week(date_str: str) -> Tuple[int, int]:
    y, m, d = int(date_str[:4]), int(date_str[5:7]), int(date_str[8:10])
    ic = dt.date(y, m, d).isocalendar()
    return (ic[0], ic[1])


def simulate_long_exit(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    entry_idx: int,
    stop: float,
    target: Optional[float],
    max_bars: int,
) -> Tuple[int, float, str]:
    n = len(c)
    last_idx = min(n - 1, entry_idx + max_bars - 1)
    for k in range(entry_idx, last_idx + 1):
        if o[k] <= stop:
            return k, float(o[k]), "GAP_STOP"
        if l[k] <= stop:
            return k, float(stop), "STOP"
        if target is not None and h[k] >= target:
            return k, float(target), "TARGET"
    return last_idx, float(c[last_idx]), "TIME"


def build_long_trade(
    symbol: str,
    strategy: str,
    dates: List[str],
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    sig_idx: int,
    stop: float,
    r_target: Optional[float],
    max_bars: int,
    score: float = 0.0,
) -> Optional[Trade]:
    entry_idx = sig_idx + 1
    if entry_idx >= len(c):
        return None
    entry = float(o[entry_idx])
    if entry <= 0:
        return None
    risk = entry - stop
    if risk <= 0 or risk / entry < 0.005 or risk / entry > 0.16:
        return None
    target = (entry + r_target * risk) if r_target is not None else None
    exit_idx, exit_price, reason = simulate_long_exit(o, h, l, c, entry_idx, stop, target, max_bars)
    net_pnl = (exit_price - entry) - entry * ROUND_TRIP_COST
    return Trade(
        symbol=symbol,
        strategy=strategy,
        signal_date=dates[sig_idx],
        entry_date=dates[entry_idx],
        exit_date=dates[exit_idx],
        entry=entry,
        stop=stop,
        target=target,
        exit_price=exit_price,
        exit_reason=reason,
        bars_held=exit_idx - entry_idx + 1,
        net_ret_pct=(net_pnl / entry) * 100.0,
        r_mult=net_pnl / risk,
        score=score,
    )


def summarize(trades: List[Trade], total_weeks: float) -> Dict:
    n = len(trades)
    if n == 0:
        return {"n": 0, "calls_per_week": 0.0}
    wins = sum(1 for t in trades if t.r_mult > 0)
    wr = (wins / n) * 100.0
    wr_lo, wr_hi = wilson_ci(wins, n)
    rs = [t.r_mult for t in trades]
    er, er_lo, er_hi = mean_ci(rs)
    pos_sum = sum(r for r in rs if r > 0)
    neg_sum = -sum(r for r in rs if r < 0)
    pf = (pos_sum / neg_sum) if neg_sum > 0 else float("inf")
    return {
        "n": n,
        "calls_per_week": round(n / max(total_weeks, 1e-6), 2),
        "wins": wins,
        "win_rate_pct": round(wr, 2),
        "wr_95ci": [round(wr_lo, 2), round(wr_hi, 2)],
        "expectancy_r": round(er, 4),
        "er_95ci": [round(er_lo, 4), round(er_hi, 4)],
        "median_r": round(float(np.median(rs)), 4),
        "total_r": round(float(np.sum(rs)), 2),
        "profit_factor": round(pf, 3),
        "avg_net_ret_pct": round(float(np.mean([t.net_ret_pct for t in trades])), 3),
        "avg_bars": round(float(np.mean([t.bars_held for t in trades])), 1),
    }


def calibrate_top5_wk(trades: List[Trade]) -> Tuple[List[Trade], List[Trade]]:
    by_week: Dict[Tuple[int, int], List[Trade]] = {}
    for t in trades:
        by_week.setdefault(iso_week(t.signal_date), []).append(t)
    selected: List[Trade] = []
    for wk in sorted(by_week.keys()):
        cands = sorted(by_week[wk], key=lambda x: x.score, reverse=True)
        seen = set()
        picked = 0
        for cand in cands:
            if cand.symbol in seen:
                continue
            seen.add(cand.symbol)
            selected.append(cand)
            picked += 1
            if picked >= 5:
                break
    return (
        [t for t in selected if t.signal_date <= TRAIN_END],
        [t for t in selected if t.signal_date > TRAIN_END],
    )


def main() -> None:
    with open(BENCH_PATH, "r", encoding="utf-8") as f:
        braw = json.load(f)
    bcand = braw["candles"]
    bench_close_by_date: Dict[str, float] = {str(r[0])[:10]: float(r[4]) for r in bcand}

    with open(UNIVERSE_PATH, "r", encoding="utf-8") as f:
        u = json.load(f)
    syms = [x["symbol"] for x in u["stocks"]]

    stocks = []
    for sym in syms:
        p = os.path.join(OHLCV_DIR, f"{sym}.json")
        if not os.path.exists(p):
            continue
        with open(p, "r", encoding="utf-8") as f:
            raw = json.load(f)
        candles = raw.get("candles", [])
        if len(candles) < 260:
            continue
        dates = [str(r[0])[:10] for r in candles]
        o = np.array([float(r[1]) for r in candles], dtype=float)
        h = np.array([float(r[2]) for r in candles], dtype=float)
        l = np.array([float(r[3]) for r in candles], dtype=float)
        c = np.array([float(r[4]) for r in candles], dtype=float)
        v = np.array([float(r[5]) for r in candles], dtype=float)
        stocks.append({
            "symbol": sym,
            "dates": dates,
            "o": o,
            "h": h,
            "l": l,
            "c": c,
            "v": v,
            "atr": compute_wilder_atr(h, l, c, 14),
            "ema20": compute_ema(c, 20),
            "ema50": compute_ema(c, 50),
            "ema200": compute_ema(c, 200),
            "vwap20": compute_rolling_vwap(h, l, c, v, 20),
        })

    all_dates = sorted({d for s in stocks for d in s["dates"]})
    train_dates = [d for d in all_dates if d <= TRAIN_END]
    oos_dates = [d for d in all_dates if d > TRAIN_END]
    tw_train = max(1.0, len(train_dates) / 5.0)
    tw_oos = max(1.0, len(oos_dates) / 5.0)
    tw_all = max(1.0, len(all_dates) / 5.0)

    print(f"Loaded {len(stocks)} stocks | Dates: {all_dates[0]} -> {all_dates[-1]}")

    buckets: Dict[str, List[Trade]] = {
        "NS1_rel_mom_vs_nifty_7d": [],
        "NS1_ctrl_pos_ret_only_7d": [],
        "NS2_trend_pullback_3R": [],
        "NS3_support_bounce_2R": [],
        "NS4_range_fade_long_2R": [],
        "NS5_vwap_reclaim_1p5R": [],
        "NS5_ctrl_any_vwap_cross_1p5R": [],
    }

    for s in stocks:
        sym = s["symbol"]
        dates = s["dates"]
        o, h, l, c, v = s["o"], s["h"], s["l"], s["c"], s["v"]
        atr, ema20, ema50, ema200, vwap = s["atr"], s["ema20"], s["ema50"], s["ema200"], s["vwap20"]
        n = len(c)

        last_ns2 = last_ns3 = last_ns4 = last_ns5 = last_ns5c = -1
        prev_wk = None

        for i in range(210, n - 1):
            a = float(atr[i - 1])
            if not np.isfinite(a) or a <= 0:
                continue
            d_i = dates[i]
            wk = iso_week(d_i)
            is_first_of_week = (wk != prev_wk)
            prev_wk = wk

            avg_vol20 = float(np.mean(v[i - 20 : i]))
            vol_ratio = (v[i] / avg_vol20) if avg_vol20 > 0 else 1.0
            br = h[i] - l[i]
            close_pos = (c[i] - l[i]) / br if br > 0 else 0.5

            # NS1: Relative momentum vs NIFTYBEES (first trading day of week -> evaluate prior 20 complete days)
            if is_first_of_week and i >= 21:
                d_prev = dates[i - 1]
                d_20 = dates[i - 21]
                if d_prev in bench_close_by_date and d_20 in bench_close_by_date and c[i - 21] > 0:
                    stock_gf = c[i - 1] / c[i - 21]
                    bench_gf = bench_close_by_date[d_prev] / bench_close_by_date[d_20]
                    if bench_gf > 0 and stock_gf > 1.0:
                        rel_gf = stock_gf / bench_gf
                        stop1 = float(o[i + 1] - 2.0 * a)
                        tc = build_long_trade(sym, "NS1_ctrl_pos_ret_only_7d", dates, o, h, l, c, i, stop1, None, 7, score=stock_gf)
                        if tc:
                            buckets["NS1_ctrl_pos_ret_only_7d"].append(tc)
                        if rel_gf > 1.05:
                            t1 = build_long_trade(sym, "NS1_rel_mom_vs_nifty_7d", dates, o, h, l, c, i, stop1, None, 7, score=rel_gf)
                            if t1:
                                buckets["NS1_rel_mom_vs_nifty_7d"].append(t1)

            # NS2: Trend pullback (3R, rising EMA ribbon, dip to EMA20 + turn up)
            if (
                i > last_ns2
                and np.isfinite(ema20[i])
                and np.isfinite(ema50[i])
                and np.isfinite(ema200[i])
                and np.isfinite(ema20[i - 10])
                and c[i] > ema50[i] > ema200[i]
                and ema20[i] > ema50[i]
                and ema20[i] > ema20[i - 10]
                and l[i - 1] <= ema20[i - 1]
                and c[i] > ema20[i]
                and c[i] > h[i - 1]
            ):
                stop2 = float(min(l[i], l[i - 1]) - 0.15 * a)
                score2 = vol_ratio * 0.5 + close_pos + (ema20[i] / ema50[i] - 1.0) * 10.0
                t2 = build_long_trade(sym, "NS2_trend_pullback_3R", dates, o, h, l, c, i, stop2, 3.0, 25, score=score2)
                if t2:
                    buckets["NS2_trend_pullback_3R"].append(t2)
                    last_ns2 = i + 5

            # NS3: Support bounce (2R, >=2 touches near 30d low zone, bullish close)
            if i > last_ns3 and i >= 32:
                L30 = float(np.min(l[i - 30 : i]))
                zone_hi = L30 + 0.5 * a
                touches = int(np.sum(l[i - 30 : i] <= zone_hi))
                if touches >= 2 and l[i] <= zone_hi and c[i] > L30 and c[i] > o[i] and close_pos >= 0.60:
                    stop3 = float(min(l[i], L30) - 0.25 * a)
                    score3 = touches * 0.3 + vol_ratio * 0.4 + close_pos
                    t3 = build_long_trade(sym, "NS3_support_bounce_2R", dates, o, h, l, c, i, stop3, 2.0, 20, score=score3)
                    if t3:
                        buckets["NS3_support_bounce_2R"].append(t3)
                        last_ns3 = i + 5

            # NS4: Range fade long (2R, flat EMA50, bottom 20% of 30d range)
            if i > last_ns4 and i >= 32 and np.isfinite(ema50[i]) and np.isfinite(ema50[i - 20]):
                flat = abs(ema50[i] - ema50[i - 20]) / ema50[i] < 0.02
                L30 = float(np.min(l[i - 30 : i]))
                H30 = float(np.max(h[i - 30 : i]))
                rng_pct = (H30 - L30) / max(L30, 1e-6)
                if flat and 0.06 <= rng_pct <= 0.18:
                    pos = (c[i] - L30) / max(H30 - L30, 1e-6)
                    if 0.0 <= pos <= 0.20 and c[i] > o[i]:
                        stop4 = float(min(l[i], L30) - 0.15 * a)
                        score4 = (0.25 - pos) * 4.0 + vol_ratio * 0.3
                        t4 = build_long_trade(sym, "NS4_range_fade_long_2R", dates, o, h, l, c, i, stop4, 2.0, 15, score=score4)
                        if t4:
                            buckets["NS4_range_fade_long_2R"].append(t4)
                            last_ns4 = i + 5

            # NS5: Rolling 20d VWAP reclaim (1.5R, 3 closes below then close above) + Control
            if np.isfinite(vwap[i]) and np.isfinite(vwap[i - 1]) and np.isfinite(vwap[i - 2]) and np.isfinite(vwap[i - 3]):
                cross_up = c[i] > vwap[i] and c[i - 1] < vwap[i - 1]
                if i > last_ns5c and cross_up:
                    stop5c = float(min(l[i - 3 : i]))
                    t5c = build_long_trade(sym, "NS5_ctrl_any_vwap_cross_1p5R", dates, o, h, l, c, i, stop5c, 1.5, 18, score=vol_ratio)
                    if t5c:
                        buckets["NS5_ctrl_any_vwap_cross_1p5R"].append(t5c)
                        last_ns5c = i + 5
                three_below = (c[i - 1] < vwap[i - 1]) and (c[i - 2] < vwap[i - 2]) and (c[i - 3] < vwap[i - 3])
                if i > last_ns5 and c[i] > vwap[i] and three_below:
                    stop5 = float(min(l[i - 3 : i]))
                    t5 = build_long_trade(sym, "NS5_vwap_reclaim_1p5R", dates, o, h, l, c, i, stop5, 1.5, 18, score=vol_ratio)
                    if t5:
                        buckets["NS5_vwap_reclaim_1p5R"].append(t5)
                        last_ns5 = i + 5

    results = {
        "meta": {
            "universe_count": len(stocks),
            "date_start": all_dates[0],
            "date_end": all_dates[-1],
            "train_end": TRAIN_END,
            "train_weeks": round(tw_train, 1),
            "oos_weeks": round(tw_oos, 1),
            "round_trip_cost_pct": ROUND_TRIP_COST * 100.0,
            "benchmark": "NIFTYBEES",
        },
        "strategies": {},
    }

    for name, trs in buckets.items():
        tr_is = [t for t in trs if t.signal_date <= TRAIN_END]
        tr_oos = [t for t in trs if t.signal_date > TRAIN_END]
        results["strategies"][name] = {
            "train": summarize(tr_is, tw_train),
            "oos": summarize(tr_oos, tw_oos),
            "full": summarize(trs, tw_all),
        }

    for src_name, cal_name in [
        ("NS1_rel_mom_vs_nifty_7d", "NS1_rel_mom_vs_nifty_TOP5wk"),
        ("NS2_trend_pullback_3R", "NS2_trend_pullback_3R_TOP5wk"),
        ("NS3_support_bounce_2R", "NS3_support_bounce_2R_TOP5wk"),
        ("NS4_range_fade_long_2R", "NS4_range_fade_long_2R_TOP5wk"),
    ]:
        c_tr, c_oos = calibrate_top5_wk(buckets[src_name])
        results["strategies"][cal_name] = {
            "train": summarize(c_tr, tw_train),
            "oos": summarize(c_oos, tw_oos),
            "full": summarize(c_tr + c_oos, tw_all),
        }

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print("\n=== NON-SWEEP BACKTEST RESULTS (Net of 0.28% Zerodha Delivery Cost) ===")
    hdr = f"{'Strategy':<34} | {'Split':<5} | {'N':>6} | {'/Wk':>5} | {'WR% (95% CI)':<21} | {'E(R) (95% CI)':<24} | {'PF':>5}"
    print(hdr)
    print("-" * len(hdr))
    for name, block in results["strategies"].items():
        for sp in ("train", "oos"):
            m = block[sp]
            if m["n"] == 0:
                continue
            wr_s = f"{m['win_rate_pct']:5.1f}% [{m['wr_95ci'][0]:4.1f},{m['wr_95ci'][1]:4.1f}]"
            er_s = f"{m['expectancy_r']:+.3f} [{m['er_95ci'][0]:+.3f},{m['er_95ci'][1]:+.3f}]"
            print(f"{name:<34} | {sp:<5} | {m['n']:>6} | {m['calls_per_week']:>5.1f} | {wr_s:<21} | {er_s:<24} | {m['profit_factor']:>5.2f}")
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
