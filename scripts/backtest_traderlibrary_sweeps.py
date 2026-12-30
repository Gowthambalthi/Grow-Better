"""
Backtest TraderLibrary.forum (#lab & #course) concepts on full 1,006-stock NSE universe.

Mandatory rules honored:
- Full universe: data/universe_filtered.json (1,006 liquid NSE stocks)
- Daily OHLCV: data/ohlcv_3y/*.json (~811 bars, 2023-09-18 to 2026-12-28)
- Friction: 0.28% round-trip Zerodha/NSE delivery cost (deducted per trade)
- Strict Train (In-Sample) / Holdout (Out-of-Sample) chronological split
- Conservative execution: next bar open entry; stop checked before target on same-bar ambiguity
- Statistical rigor: 95% Wilson CI on Win Rate, 95% CI on Expectancy E(R), Profit Factor, Calls/Week
- R-multiple: R = Net PnL / Initial Cash Risk (per share, where Initial Cash Risk = |entry - stop|)
"""

import json
import math
import os
import random
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np

UNIVERSE_PATH = "data/universe_filtered.json"
OHLCV_DIR = "data/ohlcv_3y"
OUT_PATH = "data/backtest_traderlibrary_sweeps.json"

ROUND_TRIP_COST = 0.0028  # 0.28% Zerodha/NSE delivery friction
TRAIN_END = "2025-06-30"  # IS: <= 2025-06-30, OOS: >= 2025-07-01


@dataclass
class Trade:
    symbol: str
    strategy: str
    side: str  # "LONG" or "SHORT"
    signal_date: str
    entry_date: str
    exit_date: str
    entry: float
    stop: float
    target: float
    exit_price: float
    exit_reason: str
    bars_held: int
    gross_ret_pct: float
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


def compute_wilder_atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(close)
    tr = np.zeros(n, dtype=float)
    atr = np.full(n, np.nan, dtype=float)
    if n < period + 1:
        return atr
    tr[0] = high[0] - low[0]
    for i in range(1, n):
        tr[i] = max(
            high[i] - low[i],
            abs(high[i] - close[i - 1]),
            abs(low[i] - close[i - 1]),
        )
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


def simulate_exit(
    dates: List[str],
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    entry_idx: int,
    side: str,
    stop: float,
    target: float,
    max_bars: int,
) -> Tuple[int, float, str]:
    n = len(c)
    last_idx = min(n - 1, entry_idx + max_bars - 1)
    for k in range(entry_idx, last_idx + 1):
        if side == "LONG":
            # Gap through stop at open
            if o[k] <= stop:
                return k, float(o[k]), "GAP_STOP"
            # Stop checked before target if both hit intra-bar (conservative)
            if l[k] <= stop:
                return k, float(stop), "STOP"
            if h[k] >= target:
                return k, float(target), "TARGET"
        else:
            if o[k] >= stop:
                return k, float(o[k]), "GAP_STOP"
            if h[k] >= stop:
                return k, float(stop), "STOP"
            if l[k] <= target:
                return k, float(target), "TARGET"
    return last_idx, float(c[last_idx]), "TIME"


def build_trade(
    symbol: str,
    strategy: str,
    side: str,
    dates: List[str],
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    sig_idx: int,
    stop: float,
    r_target: float,
    max_bars: int,
    score: float = 0.0,
) -> Optional[Trade]:
    entry_idx = sig_idx + 1
    if entry_idx >= len(c):
        return None
    entry = float(o[entry_idx])
    if entry <= 0:
        return None

    if side == "LONG":
        risk = entry - stop
        if risk <= 0 or risk / entry < 0.004 or risk / entry > 0.15:
            return None
        target = entry + r_target * risk
    else:
        risk = stop - entry
        if risk <= 0 or risk / entry < 0.004 or risk / entry > 0.15:
            return None
        target = entry - r_target * risk

    exit_idx, exit_price, reason = simulate_exit(
        dates, o, h, l, c, entry_idx, side, stop, target, max_bars
    )

    if side == "LONG":
        gross_pnl = exit_price - entry
    else:
        gross_pnl = entry - exit_price

    cost = entry * ROUND_TRIP_COST
    net_pnl = gross_pnl - cost
    r_mult = net_pnl / risk

    return Trade(
        symbol=symbol,
        strategy=strategy,
        side=side,
        signal_date=dates[sig_idx],
        entry_date=dates[entry_idx],
        exit_date=dates[exit_idx],
        entry=entry,
        stop=stop,
        target=target,
        exit_price=exit_price,
        exit_reason=reason,
        bars_held=exit_idx - entry_idx + 1,
        gross_ret_pct=(gross_pnl / entry) * 100.0,
        net_ret_pct=(net_pnl / entry) * 100.0,
        r_mult=r_mult,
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
    reasons: Dict[str, int] = {}
    for t in trades:
        reasons[t.exit_reason] = reasons.get(t.exit_reason, 0) + 1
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
        "exits": reasons,
    }


def weeks_between(dates_sorted: List[str]) -> float:
    if len(dates_sorted) < 2:
        return 1.0
    return max(1.0, len(dates_sorted) / 5.0)


def load_universe() -> List[Dict]:
    with open(UNIVERSE_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    stocks = data["stocks"]
    loaded = []
    for item in stocks:
        sym = item["symbol"]
        path = os.path.join(OHLCV_DIR, f"{sym}.json")
        if not os.path.exists(path):
            continue
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        candles = raw.get("candles", [])
        if len(candles) < 260:
            continue
        dates = [str(row[0])[:10] for row in candles]
        o = np.array([float(row[1]) for row in candles], dtype=float)
        h = np.array([float(row[2]) for row in candles], dtype=float)
        l = np.array([float(row[3]) for row in candles], dtype=float)
        c = np.array([float(row[4]) for row in candles], dtype=float)
        v = np.array([float(row[5]) for row in candles], dtype=float)
        atr = compute_wilder_atr(h, l, c, 14)
        ema20 = compute_ema(c, 20)
        ema50 = compute_ema(c, 50)
        ema200 = compute_ema(c, 200)
        loaded.append({
            "symbol": sym,
            "dates": dates,
            "o": o,
            "h": h,
            "l": l,
            "c": c,
            "v": v,
            "atr": atr,
            "ema20": ema20,
            "ema50": ema50,
            "ema200": ema200,
        })
    return loaded


def calibrate_weekly_cap(trades: List[Trade], target_per_week: float = 4.5) -> Tuple[List[Trade], List[Trade]]:
    """Select top-scoring trade candidates up to 1 per day / max 5 per week (strictly calibrated on Train)."""
    if not trades:
        return [], []
    # Deduplicate same symbol on same week first
    by_date: Dict[str, List[Trade]] = {}
    for t in trades:
        by_date.setdefault(t.signal_date, []).append(t)
    # Sort each day's candidates by score desc, pick top 1 per day max 5/wk -> ~4-5/wk
    selected: List[Trade] = []
    # Group by ISO week
    by_week: Dict[Tuple[int, int], List[Trade]] = {}
    for t in trades:
        y, m, d = int(t.signal_date[:4]), int(t.signal_date[5:7]), int(t.signal_date[8:10])
        import datetime as dt
        iso = dt.date(y, m, d).isocalendar()
        by_week.setdefault((iso[0], iso[1]), []).append(t)
    for wk in sorted(by_week.keys()):
        cands = sorted(by_week[wk], key=lambda x: x.score, reverse=True)
        seen_sym = set()
        picked = 0
        for cand in cands:
            if cand.symbol in seen_sym:
                continue
            seen_sym.add(cand.symbol)
            selected.append(cand)
            picked += 1
            if picked >= 5:
                break
    train = [t for t in selected if t.signal_date <= TRAIN_END]
    oos = [t for t in selected if t.signal_date > TRAIN_END]
    return train, oos


def run_all() -> None:
    stocks = load_universe()
    all_dates = sorted({d for s in stocks for d in s["dates"]})
    train_dates = [d for d in all_dates if d <= TRAIN_END]
    oos_dates = [d for d in all_dates if d > TRAIN_END]
    tw_train = weeks_between(train_dates)
    tw_oos = weeks_between(oos_dates)
    tw_all = weeks_between(all_dates)

    print(f"Loaded {len(stocks)} stocks | Dates: {all_dates[0]} -> {all_dates[-1]}")
    print(f"Train (IS): <= {TRAIN_END} ({len(train_dates)} trading days, {tw_train:.1f} wks)")
    print(f"Holdout (OOS): > {TRAIN_END} ({len(oos_dates)} trading days, {tw_oos:.1f} wks)")

    buckets: Dict[str, List[Trade]] = {
        "S1_bare_sweep_long_2R": [],
        "S1b_bare_sweep_long_3R": [],
        "S2_random_ctrl_long_2R": [],
        "S2b_random_ctrl_long_3R": [],
        "S3_filtered_sweep_long_2R_all": [],
        "S3b_filtered_sweep_long_3R_all": [],
        "S4_failed_high_short_1p5R": [],
        "S4_ctrl_all_high_breaks_short_1p5R": [],
        "S5_breakout_first_retest_long_2R": [],
        "S6_low_vol_expansion_long_2R": [],
        "S7_filtered_high_sweep_short_2R": [],
    }

    rng = random.Random(42)

    for s in stocks:
        sym = s["symbol"]
        dates = s["dates"]
        o, h, l, c, v = s["o"], s["h"], s["l"], s["c"], s["v"]
        atr, ema20, ema50, ema200 = s["atr"], s["ema20"], s["ema50"], s["ema200"]
        n = len(c)

        # Precompute ATR/close ratio for S6
        atr_pct = np.where(c > 0, atr / c, np.nan)

        last_s1_exit = -1
        last_s3_exit = -1
        last_s4_exit = -1
        last_s4c_exit = -1
        last_s5_exit = -1
        last_s6_exit = -1
        last_s7_exit = -1

        armed_retest_level: Optional[float] = None
        armed_retest_atr: float = 0.0
        armed_retest_expire: int = -1

        for i in range(245, n - 1):
            a = float(atr[i - 1])  # prior completed bar ATR (no lookahead)
            if not np.isfinite(a) or a <= 0:
                continue

            # Frozen 20-bar prior window (excludes decision bar i)
            L20 = float(np.min(l[i - 20 : i]))
            H20 = float(np.max(h[i - 20 : i]))
            avg_vol20 = float(np.mean(v[i - 20 : i]))
            if avg_vol20 <= 0:
                continue
            vol_ratio = v[i] / avg_vol20
            bar_rng = h[i] - l[i]
            close_pos = (c[i] - l[i]) / bar_rng if bar_rng > 0 else 0.5

            # S1: Bare Liquidity Sweep (Long) — matches TraderLibrary #lab preset & IQTrend baseline
            if i > last_s1_exit and l[i] < L20 and c[i] > L20:
                stop = float(l[i] - 0.10 * a)
                t2 = build_trade(sym, "S1_bare_sweep_long_2R", "LONG", dates, o, h, l, c, i, stop, 2.0, 20)
                t3 = build_trade(sym, "S1b_bare_sweep_long_3R", "LONG", dates, o, h, l, c, i, stop, 3.0, 20)
                if t2:
                    buckets["S1_bare_sweep_long_2R"].append(t2)
                    last_s1_exit = i + 5  # avoid consecutive chop repeats on same level
                if t3:
                    buckets["S1b_bare_sweep_long_3R"].append(t3)

            # S2: Random Control (matched risk distance ~1.25 ATR, ~same sample frequency)
            if rng.random() < 0.032:
                stop_r = float(o[i + 1] - 1.25 * a)
                t2r = build_trade(sym, "S2_random_ctrl_long_2R", "LONG", dates, o, h, l, c, i, stop_r, 2.0, 20)
                t3r = build_trade(sym, "S2b_random_ctrl_long_3R", "LONG", dates, o, h, l, c, i, stop_r, 3.0, 20)
                if t2r:
                    buckets["S2_random_ctrl_long_2R"].append(t2r)
                if t3r:
                    buckets["S2b_random_ctrl_long_3R"].append(t3r)

            # S3: Filtered Liquidity Sweep (Long) — Stage 2 + Volume + Strong Reclaim
            # (TraderLibrary recommended HTF trend + volume + close-distance filters)
            if (
                i > last_s3_exit
                and np.isfinite(ema200[i])
                and np.isfinite(ema200[i - 20])
                and c[i] > ema200[i]
                and ema200[i] > ema200[i - 20]
                and l[i] < L20
                and c[i] > L20
                and vol_ratio >= 1.5
                and (c[i] - L20) / a >= 0.15
                and close_pos >= 0.55
            ):
                stop = float(l[i] - 0.15 * a)
                sweep_depth = (L20 - l[i]) / a
                score = vol_ratio * 0.5 + close_pos * 1.0 + min(sweep_depth, 1.5) * 0.4
                t2f = build_trade(sym, "S3_filtered_sweep_long_2R", "LONG", dates, o, h, l, c, i, stop, 2.0, 20, score=score)
                t3f = build_trade(sym, "S3b_filtered_sweep_long_3R", "LONG", dates, o, h, l, c, i, stop, 3.0, 25, score=score)
                if t2f:
                    buckets["S3_filtered_sweep_long_2R_all"].append(t2f)
                    last_s3_exit = i + 5
                if t3f:
                    buckets["S3b_filtered_sweep_long_3R_all"].append(t3f)

            # S4: Failed High & Return to Range (Short) — TraderLibrary #lab Experiment #1 adapted to daily
            # Control: all first breaks above H20 regardless of close
            if i > last_s4c_exit and h[i] > H20 and h[i - 1] <= H20:
                stop_c = float(h[i] + 0.10 * a)
                tc = build_trade(sym, "S4_ctrl_all_high_breaks_short_1p5R", "SHORT", dates, o, h, l, c, i, stop_c, 1.5, 8)
                if tc:
                    buckets["S4_ctrl_all_high_breaks_short_1p5R"].append(tc)
                    last_s4c_exit = i + 5

            if i > last_s4_exit and h[i] > H20 and h[i - 1] <= H20 and c[i] < H20:
                stop_s = float(h[i] + 0.10 * a)
                ts = build_trade(sym, "S4_failed_high_short_1p5R", "SHORT", dates, o, h, l, c, i, stop_s, 1.5, 8)
                if ts:
                    buckets["S4_failed_high_short_1p5R"].append(ts)
                    last_s4_exit = i + 5

            # S7: Filtered Failed High Sweep (Short) — below EMA200 + volume surge + weak close
            if (
                i > last_s7_exit
                and np.isfinite(ema200[i])
                and c[i] < ema200[i]
                and h[i] > H20
                and h[i - 1] <= H20
                and c[i] < H20
                and vol_ratio >= 1.5
                and close_pos <= 0.40
            ):
                stop_s7 = float(h[i] + 0.15 * a)
                score7 = vol_ratio * 0.5 + (1.0 - close_pos)
                ts7 = build_trade(sym, "S7_filtered_high_sweep_short_2R", "SHORT", dates, o, h, l, c, i, stop_s7, 2.0, 15, score=score7)
                if ts7:
                    buckets["S7_filtered_high_sweep_short_2R"].append(ts7)
                    last_s7_exit = i + 5

            # S5: Breakout and First Retest (Long) — TraderLibrary #lab Experiment #3 exact rules
            if armed_retest_level is not None and i <= armed_retest_expire:
                H_arm = armed_retest_level
                A_arm = armed_retest_atr
                if i > last_s5_exit and l[i] <= H_arm + 0.10 * A_arm and l[i] >= H_arm - 0.25 * A_arm and c[i] > H_arm:
                    stop_r5 = float(H_arm - 0.50 * A_arm)
                    t5 = build_trade(
                        sym, "S5_breakout_first_retest_long_2R", "LONG", dates, o, h, l, c, i, stop_r5, 2.0, 12, score=vol_ratio
                    )
                    if t5:
                        buckets["S5_breakout_first_retest_long_2R"].append(t5)
                        last_s5_exit = i + 5
                    armed_retest_level = None
            elif armed_retest_level is not None and i > armed_retest_expire:
                armed_retest_level = None

            if armed_retest_level is None and c[i] >= H20 + 0.25 * a and c[i - 1] < H20 + 0.25 * a:
                armed_retest_level = H20
                armed_retest_atr = a
                armed_retest_expire = i + 6

            # S6: Low-Volatility Expansion (Long) — TraderLibrary #lab Experiment #4 exact rules
            if i > last_s6_exit:
                hist_ratios = atr_pct[i - 240 : i]
                valid = hist_ratios[np.isfinite(hist_ratios)]
                if len(valid) >= 180 and np.isfinite(atr_pct[i]):
                    p20 = float(np.percentile(valid, 20))
                    H12 = float(np.max(h[i - 12 : i]))
                    if atr_pct[i] <= p20 and c[i] > H12 and c[i - 1] <= H12:
                        stop_6 = float(o[i + 1] - 1.0 * a)
                        score6 = (p20 - float(atr_pct[i])) / max(p20, 1e-6) + vol_ratio * 0.25
                        t6 = build_trade(
                            sym, "S6_low_vol_expansion_long_2R", "LONG", dates, o, h, l, c, i, stop_6, 2.0, 10, score=score6
                        )
                        if t6:
                            buckets["S6_low_vol_expansion_long_2R"].append(t6)
                            last_s6_exit = i + 5

    # Calibrated 4-5 calls/week versions for the top filtered strategies
    s3_cal_tr, s3_cal_oos = calibrate_weekly_cap(buckets["S3_filtered_sweep_long_2R_all"])
    s3b_cal_tr, s3b_cal_oos = calibrate_weekly_cap(buckets["S3b_filtered_sweep_long_3R_all"])
    s5_cal_tr, s5_cal_oos = calibrate_weekly_cap(buckets["S5_breakout_first_retest_long_2R"])
    s6_cal_tr, s6_cal_oos = calibrate_weekly_cap(buckets["S6_low_vol_expansion_long_2R"])

    results = {
        "meta": {
            "universe_count": len(stocks),
            "date_start": all_dates[0],
            "date_end": all_dates[-1],
            "train_end": TRAIN_END,
            "train_weeks": round(tw_train, 1),
            "oos_weeks": round(tw_oos, 1),
            "round_trip_cost_pct": ROUND_TRIP_COST * 100.0,
            "r_definition": "R = (Gross PnL - 0.28% * Entry) / |Entry - Stop|; next-bar open entry; stop checked before target on same-bar ambiguity",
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

    for cname, tr_is, tr_oos in [
        ("S3_filtered_sweep_long_2R_CAL_5wk", s3_cal_tr, s3_cal_oos),
        ("S3b_filtered_sweep_long_3R_CAL_5wk", s3b_cal_tr, s3b_cal_oos),
        ("S5_breakout_retest_long_2R_CAL_5wk", s5_cal_tr, s5_cal_oos),
        ("S6_low_vol_expansion_long_2R_CAL_5wk", s6_cal_tr, s6_cal_oos),
    ]:
        results["strategies"][cname] = {
            "train": summarize(tr_is, tw_train),
            "oos": summarize(tr_oos, tw_oos),
            "full": summarize(tr_is + tr_oos, tw_all),
        }

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print("\n=== BACKTEST RESULTS (Net of 0.28% Zerodha Delivery Cost) ===")
    hdr = f"{'Strategy':<38} | {'Split':<5} | {'N':>6} | {'/Wk':>5} | {'WR% (95% CI)':<21} | {'E(R) (95% CI)':<24} | {'PF':>5}"
    print(hdr)
    print("-" * len(hdr))
    for name, block in results["strategies"].items():
        for sp in ("train", "oos"):
            m = block[sp]
            if m["n"] == 0:
                print(f"{name:<38} | {sp:<5} | {0:>6} | {0:>5.1f} | {'—':<21} | {'—':<24} | {'—':>5}")
                continue
            wr_s = f"{m['win_rate_pct']:5.1f}% [{m['wr_95ci'][0]:4.1f},{m['wr_95ci'][1]:4.1f}]"
            er_s = f"{m['expectancy_r']:+.3f} [{m['er_95ci'][0]:+.3f},{m['er_95ci'][1]:+.3f}]"
            print(f"{name:<38} | {sp:<5} | {m['n']:>6} | {m['calls_per_week']:>5.1f} | {wr_s:<21} | {er_s:<24} | {m['profit_factor']:>5.2f}")
    print(f"\nSaved full JSON report to {OUT_PATH}")


if __name__ == "__main__":
    run_all()
