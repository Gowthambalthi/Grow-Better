"""
Regime- & Cost-Aware Intraday / Scalping Filter Test (15m NSE Universe).

Goal: Identify intraday/scalping setups that stay POSITIVE in BOTH
Train (2026-03-12 -> 2026-07-05) AND Holdout OOS (2026-07-06 -> 2026-10-01)
net of 0.07% Zerodha MIS cost AND survive 0.10% stress-test friction.
"""

import json
import math
import os
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np

UNIVERSE_PATH = "data/universe_filtered.json"
OHLCV_15M_DIR = "data/ohlcv_15m"
NIFTY_15M_PATH = "data/ohlcv_15m/NIFTYBEES.json"
OUT_PATH = "data/backtest_intraday_regime_winners.json"

MIS_COST = 0.0007
STRESS_COST = 0.0010
TRAIN_END = "2026-07-05"


@dataclass
class Trade:
    symbol: str
    strategy: str
    side: str
    date: str
    r_net: float
    r_stress: float
    bars_held: int
    score: float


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


def compute_ema(vals: np.ndarray, period: int) -> np.ndarray:
    n = len(vals)
    out = np.full(n, np.nan, dtype=float)
    if n < period:
        return out
    k = 2.0 / (period + 1.0)
    out[period - 1] = np.mean(vals[:period])
    for i in range(period, n):
        out[i] = vals[i] * k + out[i - 1] * (1.0 - k)
    return out


def compute_atr(h: np.ndarray, l: np.ndarray, c: np.ndarray, period: int = 14) -> np.ndarray:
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


def run_trade(
    sym: str, strat: str, side: str, d: str,
    o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray,
    sig_idx: int, end_idx: int, stop: float, r_tgt: float, score: float,
    min_risk_pct: float = 0.005, max_risk_pct: float = 0.045,
) -> Optional[Trade]:
    e_idx = sig_idx + 1
    if e_idx > end_idx:
        return None
    entry = float(o[e_idx])
    if entry <= 0:
        return None
    risk = (entry - stop) if side == "LONG" else (stop - entry)
    if risk <= 0 or (risk / entry) < min_risk_pct or (risk / entry) > max_risk_pct:
        return None
    target = (entry + r_tgt * risk) if side == "LONG" else (entry - r_tgt * risk)
    ex_idx = end_idx
    ex_px = float(c[end_idx])
    for k in range(e_idx, end_idx + 1):
        if side == "LONG":
            if o[k] <= stop:
                ex_idx, ex_px = k, float(o[k]); break
            if l[k] <= stop:
                ex_idx, ex_px = k, float(stop); break
            if h[k] >= target:
                ex_idx, ex_px = k, float(target); break
        else:
            if o[k] >= stop:
                ex_idx, ex_px = k, float(o[k]); break
            if h[k] >= stop:
                ex_idx, ex_px = k, float(stop); break
            if l[k] <= target:
                ex_idx, ex_px = k, float(target); break
    gross = (ex_px - entry) if side == "LONG" else (entry - ex_px)
    return Trade(
        sym, strat, side, d,
        (gross - entry * MIS_COST) / risk,
        (gross - entry * STRESS_COST) / risk,
        ex_idx - e_idx + 1,
        score,
    )


def summarize(trs: List[Trade], days: float) -> Dict:
    n = len(trs)
    if n == 0:
        return {"n": 0, "per_day": 0.0}
    wins = sum(1 for t in trs if t.r_net > 0)
    wr = wins / n * 100.0
    wr_lo, wr_hi = wilson_ci(wins, n)
    rs = [t.r_net for t in trs]
    er, er_lo, er_hi = mean_ci(rs)
    rs_s = [t.r_stress for t in trs]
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
        "avg_bars": round(float(np.mean([t.bars_held for t in trs])), 1),
    }


def main() -> None:
    # Load NIFTYBEES 15m for market regime filter (prior day close vs 10-day EMA, morning gap)
    nifty_day_close: Dict[str, float] = {}
    nifty_day_open: Dict[str, float] = {}
    with open(NIFTY_15M_PATH, "r", encoding="utf-8") as f:
        ncs = json.load(f).get("candles", [])
    n_by_d: Dict[str, List] = {}
    for r in ncs:
        n_by_d.setdefault(str(r[0])[:10], []).append(r)
    n_days = sorted(n_by_d.keys())
    n_closes = np.array([float(n_by_d[d][-1][4]) for d in n_days], dtype=float)
    n_ema10 = compute_ema(n_closes, 10)
    nifty_bull: Dict[str, bool] = {}
    nifty_gap: Dict[str, float] = {}
    for i, d in enumerate(n_days):
        if i >= 10 and np.isfinite(n_ema10[i - 1]):
            nifty_bull[d] = bool(n_closes[i - 1] > n_ema10[i - 1])
        else:
            nifty_bull[d] = True
        if i >= 1 and n_closes[i - 1] > 0:
            nifty_gap[d] = (float(n_by_d[d][0][1]) - n_closes[i - 1]) / n_closes[i - 1] * 100.0
        else:
            nifty_gap[d] = 0.0

    with open(UNIVERSE_PATH, "r", encoding="utf-8") as f:
        syms = [x["symbol"] for x in json.load(f)["stocks"]]

    buckets: Dict[str, List[Trade]] = {
        "G1_gap_down_reclaim_long_2R": [],
        "G2_gap_up_cont_long_2R": [],
        "G3_PDH_sweep_short_belowEMA_2R": [],
        "G4_gap_up_fade_short_belowEMA_2R": [],
        "G5_VWAP_reject_short_belowEMA_1p5R": [],
        "G6_PDH_sweep_short_bearNifty_2R": [],
        "G7_gap_down_reclaim_bullNifty_2R": [],
        "G8_gap_up_cont_bullNifty_2R": [],
        "G9_afternoon_breakdown_short_2R": [],
    }

    all_days = set()
    used = 0
    for sym in syms:
        p = os.path.join(OHLCV_15M_DIR, f"{sym}.json")
        if not os.path.exists(p):
            continue
        with open(p, "r", encoding="utf-8") as f:
            cs = json.load(f).get("candles", [])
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
        atr = compute_atr(h, l, c, 14)
        ema50 = compute_ema(c, 50)

        day_idx: Dict[str, List[int]] = {}
        for i, d in enumerate(dates):
            day_idx.setdefault(d, []).append(i)
        sdays = sorted(day_idx.keys())
        for d in sdays:
            all_days.add(d)

        prev_pdh = prev_pdl = prev_close = prev_open = None
        for d in sdays:
            idxs = day_idx[d]
            if len(idxs) < 10:
                continue
            s0, s_end = idxs[0], idxs[-1]
            cur_pdh = float(np.max(h[s0:s_end + 1]))
            cur_pdl = float(np.min(l[s0:s_end + 1]))
            cur_c = float(c[s_end])
            cur_o = float(o[s0])
            if prev_pdh is None or s0 < 60:
                prev_pdh, prev_pdl, prev_close, prev_open = cur_pdh, cur_pdl, cur_c, cur_o
                continue

            a0 = float(atr[s0 - 1])
            e0 = float(ema50[s0 - 1])
            if not (np.isfinite(a0) and a0 > 0 and np.isfinite(e0)):
                prev_pdh, prev_pdl, prev_close, prev_open = cur_pdh, cur_pdl, cur_c, cur_o
                continue

            gap_pct = (o[s0] - prev_close) / max(prev_close, 1e-6) * 100.0
            br0 = h[s0] - l[s0]
            cp0 = (c[s0] - l[s0]) / br0 if br0 > 0 else 0.5
            avg_v0 = float(np.mean(v[s0 - 20:s0]))
            vr0 = v[s0] / avg_v0 if avg_v0 > 0 else 1.0
            nb = nifty_bull.get(d, True)
            ng = nifty_gap.get(d, 0.0)

            # G1: Gap-down reclaim long (gap <= -1.5%, strong green bar, vol >= 2x, stock above EMA50)
            if gap_pct <= -1.5 and c[s0] > o[s0] and cp0 >= 0.65 and vr0 >= 2.0 and c[s0] > e0:
                t = run_trade(sym, "G1", "LONG", d, o, h, l, c, s0, s_end, float(l[s0] - 0.10 * a0), 2.0, vr0)
                if t:
                    buckets["G1_gap_down_reclaim_long_2R"].append(t)

            # G7: Gap-down reclaim long gated by bull NIFTY & calm NIFTY gap
            if gap_pct <= -1.5 and c[s0] > o[s0] and cp0 >= 0.65 and vr0 >= 1.5 and nb and ng > -0.8:
                t = run_trade(sym, "G7", "LONG", d, o, h, l, c, s0, s_end, float(l[s0] - 0.10 * a0), 2.0, vr0)
                if t:
                    buckets["G7_gap_down_reclaim_bullNifty_2R"].append(t)

            # G2: Gap-up cont long (gap 1%..5%, strong green, vol >= 2.5x, above EMA50)
            if 1.0 <= gap_pct <= 5.0 and c[s0] > o[s0] and cp0 >= 0.65 and vr0 >= 2.5 and c[s0] > e0:
                t = run_trade(sym, "G2", "LONG", d, o, h, l, c, s0, s_end, float(l[s0] - 0.10 * a0), 2.0, vr0)
                if t:
                    buckets["G2_gap_up_cont_long_2R"].append(t)

            # G8: Gap-up cont long gated by bull NIFTY
            if 1.0 <= gap_pct <= 5.0 and c[s0] > o[s0] and cp0 >= 0.60 and vr0 >= 2.0 and nb:
                t = run_trade(sym, "G8", "LONG", d, o, h, l, c, s0, s_end, float(l[s0] - 0.10 * a0), 2.0, vr0)
                if t:
                    buckets["G8_gap_up_cont_bullNifty_2R"].append(t)

            # G4: Gap-up fade short (gap >= 1.5%, bearish, weak close <= 0.35, vol >= 2x, below EMA50)
            if gap_pct >= 1.5 and c[s0] < o[s0] and cp0 <= 0.35 and vr0 >= 2.0 and c[s0] < e0:
                t = run_trade(sym, "G4", "SHORT", d, o, h, l, c, s0, s_end, float(h[s0] + 0.10 * a0), 2.0, vr0)
                if t:
                    buckets["G4_gap_up_fade_short_belowEMA_2R"].append(t)

            # Intraday VWAP + loop
            cum_tpv = 0.0
            cum_v = 0.0
            vwaps = np.full(len(idxs), np.nan, dtype=float)
            for j, k in enumerate(idxs):
                tp = (h[k] + l[k] + c[k]) / 3.0
                cum_tpv += tp * v[k]
                cum_v += v[k]
                if cum_v > 0:
                    vwaps[j] = cum_tpv / cum_v

            done_g3 = done_g5 = done_g6 = done_g9 = False
            for j, k in enumerate(idxs):
                if j == 0 or k >= s_end:
                    continue
                t_str = times[k]
                ak = float(atr[k - 1])
                ek = float(ema50[k])
                if not (np.isfinite(ak) and ak > 0 and np.isfinite(ek)):
                    continue
                avg_vk = float(np.mean(v[k - 20:k]))
                vrk = v[k] / avg_vk if avg_vk > 0 else 1.0
                brk = h[k] - l[k]
                cpk = (c[k] - l[k]) / brk if brk > 0 else 0.5

                # G3: PDH sweep short below EMA50 (09:30-12:30)
                if not done_g3 and "09:30" <= t_str <= "12:30" and h[k] > prev_pdh and c[k] < prev_pdh and c[k] < ek and vrk >= 2.0 and cpk <= 0.40:
                    done_g3 = True
                    t = run_trade(sym, "G3", "SHORT", d, o, h, l, c, k, s_end, float(h[k] + 0.10 * ak), 2.0, vrk)
                    if t:
                        buckets["G3_PDH_sweep_short_belowEMA_2R"].append(t)

                # G6: PDH sweep short on bear NIFTY days
                if not done_g6 and not nb and "09:30" <= t_str <= "12:30" and h[k] > prev_pdh and c[k] < prev_pdh and vrk >= 1.5 and cpk <= 0.45:
                    done_g6 = True
                    t = run_trade(sym, "G6", "SHORT", d, o, h, l, c, k, s_end, float(h[k] + 0.10 * ak), 2.0, vrk)
                    if t:
                        buckets["G6_PDH_sweep_short_bearNifty_2R"].append(t)

                # G5: VWAP reject short below EMA50 (09:45-12:30)
                if not done_g5 and "09:45" <= t_str <= "12:30" and j >= 3 and np.isfinite(vwaps[j]) and c[k] < vwaps[j] and c[k] < ek and vrk >= 1.5:
                    if all(c[idxs[j - m]] > vwaps[j - m] for m in (1, 2, 3)):
                        done_g5 = True
                        st = float(max(h[idxs[j - 1]], h[idxs[j - 2]], h[idxs[j - 3]]))
                        t = run_trade(sym, "G5", "SHORT", d, o, h, l, c, k, s_end, st, 1.5, vrk)
                        if t:
                            buckets["G5_VWAP_reject_short_belowEMA_1p5R"].append(t)

                # G9: Midday/Afternoon breakdown below morning low (11:30-13:30) + below VWAP + vol >= 2x
                if not done_g9 and "11:30" <= t_str <= "13:30" and j >= 8 and np.isfinite(vwaps[j]):
                    mlo = float(np.min(l[idxs[:j]]))
                    if c[k] < mlo and c[k - 1] >= mlo and c[k] < vwaps[j] and c[k] < ek and vrk >= 2.0 and cpk <= 0.35:
                        done_g9 = True
                        t = run_trade(sym, "G9", "SHORT", d, o, h, l, c, k, s_end, float(h[k] + 0.10 * ak), 2.0, vrk)
                        if t:
                            buckets["G9_afternoon_breakdown_short_2R"].append(t)

            prev_pdh, prev_pdl, prev_close, prev_open = cur_pdh, cur_pdl, cur_c, cur_o

    sd = sorted(all_days)
    tr_d = len([d for d in sd if d <= TRAIN_END])
    oos_d = len([d for d in sd if d > TRAIN_END])
    print(f"Loaded {used} stocks | Train: {tr_d}d | OOS: {oos_d}d")

    out = {"meta": {"universe": used, "train_days": tr_d, "oos_days": oos_d, "mis_cost": MIS_COST, "stress_cost": STRESS_COST}, "strategies": {}}
    hdr = f"{'Strategy':<36} | {'Split':<5} | {'N':>5} | {'/Day':>4} | {'WR% (95% CI)':<21} | {'E(R) (95% CI)':<24} | {'PF':>5} | {'PF@.10':>6}"
    print("\n=== REGIME & COST-AWARE INTRADAY/SCALPING (Net of 0.07% MIS) ===")
    print(hdr)
    print("-" * len(hdr))
    for name, trs in buckets.items():
        s_is = summarize([t for t in trs if t.date <= TRAIN_END], tr_d)
        s_oos = summarize([t for t in trs if t.date > TRAIN_END], oos_d)
        out["strategies"][name] = {"train": s_is, "oos": s_oos}
        for sp, m in (("train", s_is), ("oos", s_oos)):
            if m["n"] == 0:
                print(f"{name:<36} | {sp:<5} | {0:>5} | {0:>4.1f} | {'—':<21} | {'—':<24} | {'—':>5} | {'—':>6}")
                continue
            wr_s = f"{m['win_rate_pct']:5.1f}% [{m['wr_95ci'][0]:4.1f},{m['wr_95ci'][1]:4.1f}]"
            er_s = f"{m['expectancy_r']:+.3f} [{m['er_95ci'][0]:+.3f},{m['er_95ci'][1]:+.3f}]"
            print(f"{name:<36} | {sp:<5} | {m['n']:>5} | {m['per_day']:>4.1f} | {wr_s:<21} | {er_s:<24} | {m['profit_factor']:>5.2f} | {m['stress_010_pf']:>6.2f}")

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
