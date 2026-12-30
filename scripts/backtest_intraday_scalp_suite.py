"""
Intraday & Scalping Strategy Suite on Full NSE 1,006-Stock Universe (15m Candles).

Data: data/ohlcv_15m/*.json (~3,170 15m bars/stock, 2026-03-27 to 2026-10-01)
Friction: 0.07% round-trip Zerodha MIS intraday cost (also prints 0.10% stress-test PF/E(R) for winners)
Execution: Next 15m bar open entry; stop checked before target on same-bar ambiguity;
           mandatory square-off at 15:15 IST (no overnight risk).
Split: Chronological Train (<= 2026-07-05) / Holdout OOS (> 2026-07-05).
"""

import json
import math
import os
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np

UNIVERSE_PATH = "data/universe_filtered.json"
OHLCV_15M_DIR = "data/ohlcv_15m"
OUT_PATH = "data/backtest_intraday_scalp_suite.json"

MIS_COST = 0.0007       # 0.07% realistic Zerodha MIS round-trip cost
STRESS_COST = 0.0010    # 0.10% stress-test round-trip cost
TRAIN_END = "2026-07-05"


@dataclass
class Trade:
    symbol: str
    strategy: str
    side: str
    date: str
    entry_time: str
    entry: float
    stop: float
    target: float
    exit_price: float
    exit_reason: str
    bars_held: int
    r_mult: float
    r_stress: float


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


def compute_atr_wilder(h: np.ndarray, l: np.ndarray, c: np.ndarray, period: int = 14) -> np.ndarray:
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


def simulate_intraday_exit(
    o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray,
    entry_idx: int, day_end_idx: int, side: str, stop: float, target: float
) -> Tuple[int, float, str]:
    for k in range(entry_idx, day_end_idx + 1):
        if side == "LONG":
            if o[k] <= stop:
                return k, float(o[k]), "GAP_STOP"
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
    return day_end_idx, float(c[day_end_idx]), "EOD"


def make_trade(
    sym: str, strat: str, side: str, d_str: str, entry_t: str,
    o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray,
    sig_idx: int, day_end_idx: int, stop: float, r_target: float
) -> Optional[Trade]:
    entry_idx = sig_idx + 1
    if entry_idx > day_end_idx:
        return None
    entry = float(o[entry_idx])
    if entry <= 0:
        return None
    risk = (entry - stop) if side == "LONG" else (stop - entry)
    if risk <= 0 or (risk / entry) < 0.002 or (risk / entry) > 0.05:
        return None
    target = (entry + r_target * risk) if side == "LONG" else (entry - r_target * risk)
    ex_idx, ex_px, reason = simulate_intraday_exit(o, h, l, c, entry_idx, day_end_idx, side, stop, target)
    gross = (ex_px - entry) if side == "LONG" else (entry - ex_px)
    r_net = (gross - entry * MIS_COST) / risk
    r_str = (gross - entry * STRESS_COST) / risk
    return Trade(sym, strat, side, d_str, entry_t, entry, stop, target, ex_px, reason, ex_idx - entry_idx + 1, r_net, r_str)


def summarize(trades: List[Trade], days: float) -> Dict:
    n = len(trades)
    if n == 0:
        return {"n": 0, "per_day": 0.0}
    wins = sum(1 for t in trades if t.r_mult > 0)
    wr = (wins / n) * 100.0
    wr_lo, wr_hi = wilson_ci(wins, n)
    rs = [t.r_mult for t in trades]
    er, er_lo, er_hi = mean_ci(rs)
    rs_s = [t.r_stress for t in trades]
    er_s = float(np.mean(rs_s))
    pos = sum(r for r in rs if r > 0)
    neg = -sum(r for r in rs if r < 0)
    pf = pos / neg if neg > 0 else float("inf")
    pos_s = sum(r for r in rs_s if r > 0)
    neg_s = -sum(r for r in rs_s if r < 0)
    pf_s = pos_s / neg_s if neg_s > 0 else float("inf")
    return {
        "n": n,
        "per_day": round(n / max(days, 1.0), 1),
        "win_rate_pct": round(wr, 2),
        "wr_95ci": [round(wr_lo, 2), round(wr_hi, 2)],
        "expectancy_r": round(er, 4),
        "er_95ci": [round(er_lo, 4), round(er_hi, 4)],
        "profit_factor": round(pf, 3),
        "stress_010_er": round(er_s, 4),
        "stress_010_pf": round(pf_s, 3),
        "total_r": round(float(np.sum(rs)), 2),
        "avg_bars": round(float(np.mean([t.bars_held for t in trades])), 1),
    }


def main() -> None:
    with open(UNIVERSE_PATH, "r", encoding="utf-8") as f:
        syms = [x["symbol"] for x in json.load(f)["stocks"]]

    buckets: Dict[str, List[Trade]] = {
        "I1_PDH_sweep_short_2R": [],
        "I2_PDL_sweep_long_2R": [],
        "I3_gap_up_cont_long_2R": [],
        "I4_gap_up_fade_short_2R": [],
        "I5_gap_down_reclaim_long_2R": [],
        "I6_ORB15_breakout_long_2R": [],
        "I7_VWAP_reclaim_long_1p5R": [],
        "I8_VWAP_reject_short_1p5R": [],
        "I9_gap_up_sweep_PDH_short_2R": [],
        "I10_gap_down_sweep_PDL_long_2R": [],
    }

    all_days = set()
    used = 0

    for sym in syms:
        p = os.path.join(OHLCV_15M_DIR, f"{sym}.json")
        if not os.path.exists(p):
            continue
        with open(p, "r", encoding="utf-8") as f:
            raw = json.load(f)
        cs = raw.get("candles", [])
        if len(cs) < 200:
            continue
        used += 1
        ts = [str(r[0]) for r in cs]
        dates = [t[:10] for t in ts]
        times = [t[11:16] for t in ts]
        o = np.array([float(r[1]) for r in cs], dtype=float)
        h = np.array([float(r[2]) for r in cs], dtype=float)
        l = np.array([float(r[3]) for r in cs], dtype=float)
        c = np.array([float(r[4]) for r in cs], dtype=float)
        v = np.array([float(r[5]) for r in cs], dtype=float)
        atr = compute_atr_wilder(h, l, c, 14)

        # Group bar indices by day
        day_indices: Dict[str, List[int]] = {}
        for idx, d in enumerate(dates):
            day_indices.setdefault(d, []).append(idx)
        sorted_days = sorted(day_indices.keys())
        for d in sorted_days:
            all_days.add(d)

        prev_pdh = prev_pdl = prev_close = None
        for di, d in enumerate(sorted_days):
            idxs = day_indices[d]
            if len(idxs) < 10:
                continue
            s0, s_end = idxs[0], idxs[-1]
            cur_pdh = float(np.max(h[s0:s_end + 1]))
            cur_pdl = float(np.min(l[s0:s_end + 1]))
            cur_close = float(c[s_end])

            if prev_pdh is None or s0 < 25:
                prev_pdh, prev_pdl, prev_close = cur_pdh, cur_pdl, cur_close
                continue

            gap_pct = (o[s0] - prev_close) / max(prev_close, 1e-6) * 100.0
            a0 = float(atr[s0 - 1])
            if not np.isfinite(a0) or a0 <= 0:
                prev_pdh, prev_pdl, prev_close = cur_pdh, cur_pdl, cur_close
                continue

            # Bar 0 (09:15-09:30) stats
            br0 = h[s0] - l[s0]
            cp0 = (c[s0] - l[s0]) / br0 if br0 > 0 else 0.5
            avg_v20_0 = float(np.mean(v[s0 - 20:s0]))
            vr0 = v[s0] / avg_v20_0 if avg_v20_0 > 0 else 1.0

            # I3: Gap-up continuation (gap 1%..5%, bullish strong 1st bar, vol >= 2x)
            if 1.0 <= gap_pct <= 5.0 and c[s0] > o[s0] and cp0 >= 0.60 and vr0 >= 2.0:
                t = make_trade(sym, "I3_gap_up_cont_long_2R", "LONG", d, times[s0 + 1], o, h, l, c, s0, s_end, float(l[s0] - 0.10 * a0), 2.0)
                if t:
                    buckets["I3_gap_up_cont_long_2R"].append(t)

            # I4: Gap-up fade (gap >= 1.5%, bearish 1st bar, weak close <= 0.35, vol >= 1.5x)
            if gap_pct >= 1.5 and c[s0] < o[s0] and cp0 <= 0.35 and vr0 >= 1.5:
                t = make_trade(sym, "I4_gap_up_fade_short_2R", "SHORT", d, times[s0 + 1], o, h, l, c, s0, s_end, float(h[s0] + 0.10 * a0), 2.0)
                if t:
                    buckets["I4_gap_up_fade_short_2R"].append(t)

            # I5: Gap-down reclaim (gap <= -1.5%, bullish 1st bar, strong close >= 0.65, vol >= 1.5x)
            if gap_pct <= -1.5 and c[s0] > o[s0] and cp0 >= 0.65 and vr0 >= 1.5:
                t = make_trade(sym, "I5_gap_down_reclaim_long_2R", "LONG", d, times[s0 + 1], o, h, l, c, s0, s_end, float(l[s0] - 0.10 * a0), 2.0)
                if t:
                    buckets["I5_gap_down_reclaim_long_2R"].append(t)

            # I9: Gap-up sweeping PDH and closing back below on bar 0 (Short)
            if gap_pct >= 0.5 and h[s0] > prev_pdh and c[s0] < prev_pdh and cp0 <= 0.45:
                t = make_trade(sym, "I9_gap_up_sweep_PDH_short_2R", "SHORT", d, times[s0 + 1], o, h, l, c, s0, s_end, float(h[s0] + 0.10 * a0), 2.0)
                if t:
                    buckets["I9_gap_up_sweep_PDH_short_2R"].append(t)

            # I10: Gap-down sweeping PDL and closing back above on bar 0 (Long)
            if gap_pct <= -0.5 and l[s0] < prev_pdl and c[s0] > prev_pdl and cp0 >= 0.55:
                t = make_trade(sym, "I10_gap_down_sweep_PDL_long_2R", "LONG", d, times[s0 + 1], o, h, l, c, s0, s_end, float(l[s0] - 0.10 * a0), 2.0)
                if t:
                    buckets["I10_gap_down_sweep_PDL_long_2R"].append(t)

            # Compute intraday cumulative VWAP
            cum_tpv = 0.0
            cum_v = 0.0
            vwaps = np.full(len(idxs), np.nan, dtype=float)
            for j, k in enumerate(idxs):
                tp = (h[k] + l[k] + c[k]) / 3.0
                cum_tpv += tp * v[k]
                cum_v += v[k]
                if cum_v > 0:
                    vwaps[j] = cum_tpv / cum_v

            or_hi, or_lo = h[s0], l[s0]
            done_pdh = done_pdl = done_orb = done_vw_l = done_vw_s = False

            for j, k in enumerate(idxs):
                if j == 0 or k >= s_end:
                    continue
                ak = float(atr[k - 1])
                if not np.isfinite(ak) or ak <= 0:
                    continue
                avg_vk = float(np.mean(v[k - 20:k]))
                vrk = v[k] / avg_vk if avg_vk > 0 else 1.0
                brk = h[k] - l[k]
                cpk = (c[k] - l[k]) / brk if brk > 0 else 0.5
                t_str = times[k]

                # I1: First PDH sweep reversal (Short)
                if not done_pdh and h[k] > prev_pdh and c[k] < prev_pdh and vrk >= 1.5 and cpk <= 0.45:
                    done_pdh = True
                    t = make_trade(sym, "I1_PDH_sweep_short_2R", "SHORT", d, times[k + 1], o, h, l, c, k, s_end, float(h[k] + 0.10 * ak), 2.0)
                    if t:
                        buckets["I1_PDH_sweep_short_2R"].append(t)

                # I2: First PDL sweep reversal (Long)
                if not done_pdl and l[k] < prev_pdl and c[k] > prev_pdl and vrk >= 1.5 and cpk >= 0.55:
                    done_pdl = True
                    t = make_trade(sym, "I2_PDL_sweep_long_2R", "LONG", d, times[k + 1], o, h, l, c, k, s_end, float(l[k] - 0.10 * ak), 2.0)
                    if t:
                        buckets["I2_PDL_sweep_long_2R"].append(t)

                # I6: 15m ORB Long (bars 1..5, vol >= 1.5x)
                if not done_orb and 1 <= j <= 5 and c[k] > or_hi and vrk >= 1.5 and cpk >= 0.60:
                    done_orb = True
                    t = make_trade(sym, "I6_ORB15_breakout_long_2R", "LONG", d, times[k + 1], o, h, l, c, k, s_end, float(or_lo), 2.0)
                    if t:
                        buckets["I6_ORB15_breakout_long_2R"].append(t)

                # I7 & I8: Session VWAP Reclaim / Reject (09:45..13:30 IST, 3 consecutive bars on opposite side)
                if "09:45" <= t_str <= "13:30" and j >= 3 and np.isfinite(vwaps[j]):
                    if not done_vw_l and c[k] > vwaps[j] and vrk >= 1.2:
                        if all(c[idxs[j - m]] < vwaps[j - m] for m in (1, 2, 3)):
                            done_vw_l = True
                            st = float(min(l[idxs[j - 1]], l[idxs[j - 2]], l[idxs[j - 3]]))
                            t = make_trade(sym, "I7_VWAP_reclaim_long_1p5R", "LONG", d, times[k + 1], o, h, l, c, k, s_end, st, 1.5)
                            if t:
                                buckets["I7_VWAP_reclaim_long_1p5R"].append(t)
                    if not done_vw_s and c[k] < vwaps[j] and vrk >= 1.2:
                        if all(c[idxs[j - m]] > vwaps[j - m] for m in (1, 2, 3)):
                            done_vw_s = True
                            st = float(max(h[idxs[j - 1]], h[idxs[j - 2]], h[idxs[j - 3]]))
                            t = make_trade(sym, "I8_VWAP_reject_short_1p5R", "SHORT", d, times[k + 1], o, h, l, c, k, s_end, st, 1.5)
                            if t:
                                buckets["I8_VWAP_reject_short_1p5R"].append(t)

            prev_pdh, prev_pdl, prev_close = cur_pdh, cur_pdl, cur_close

    days_sorted = sorted(all_days)
    tr_days = len([d for d in days_sorted if d <= TRAIN_END])
    oos_days = len([d for d in days_sorted if d > TRAIN_END])
    print(f"Loaded {used} stocks | Days: {days_sorted[0]} -> {days_sorted[-1]} | Train: {tr_days}d | OOS: {oos_days}d")

    out = {
        "meta": {
            "universe_count": used,
            "date_start": days_sorted[0],
            "date_end": days_sorted[-1],
            "train_end": TRAIN_END,
            "train_days": tr_days,
            "oos_days": oos_days,
            "mis_cost_pct": MIS_COST * 100.0,
            "stress_cost_pct": STRESS_COST * 100.0,
        },
        "strategies": {},
    }

    hdr = f"{'Strategy':<32} | {'Split':<5} | {'N':>6} | {'/Day':>5} | {'WR% (95% CI)':<21} | {'E(R) (95% CI)':<24} | {'PF':>5} | {'PF@.10':>6}"
    print("\n=== INTRADAY & SCALPING 15M BACKTEST (Net of 0.07% Zerodha MIS Cost) ===")
    print(hdr)
    print("-" * len(hdr))
    for name, trs in buckets.items():
        tr_is = [t for t in trs if t.date <= TRAIN_END]
        tr_oos = [t for t in trs if t.date > TRAIN_END]
        s_is = summarize(tr_is, tr_days)
        s_oos = summarize(tr_oos, oos_days)
        out["strategies"][name] = {"train": s_is, "oos": s_oos, "full": summarize(trs, len(days_sorted))}
        for sp, m in (("train", s_is), ("oos", s_oos)):
            if m["n"] == 0:
                continue
            wr_s = f"{m['win_rate_pct']:5.1f}% [{m['wr_95ci'][0]:4.1f},{m['wr_95ci'][1]:4.1f}]"
            er_s = f"{m['expectancy_r']:+.3f} [{m['er_95ci'][0]:+.3f},{m['er_95ci'][1]:+.3f}]"
            print(f"{name:<32} | {sp:<5} | {m['n']:>6} | {m['per_day']:>5.1f} | {wr_s:<21} | {er_s:<24} | {m['profit_factor']:>5.2f} | {m['stress_010_pf']:>6.2f}")

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
