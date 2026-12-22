"""
5m Liquidity Sweep + 1m Order-Flow & Microstructure Confirmation Backtest
=========================================================================
Tests across all 1,006 liquid NSE stocks (data/universe_filtered.json)
using full 1-minute OHLCV history (data/ohlcv_1m_full/*.json, 2024-06-05 to 2026-10-06).

Evaluates:
1. Baseline 5m Sweep + 1m close back inside (1.0R, 1.5R, 2.0R)
2. C1: 1m Initiative Delta Proxy (CLV <= -0.35 / >= +0.35) + 1m Vol >= 1.5x
3. C2: 1m Absorption Climax (poke vol >= 2.0x + wick >= 40%) + 1m reversal
4. C3: 1m Micro-Structure Shift (CHoCH: breaks prior 3-bar 1m low/high within 3 mins)
5. C4: 5m Wick >= 50% + 1m Delta + RVOL >= 1.5x
6. C5: VWAP Extension (>= 0.3% from VWAP) with Target = VWAP (Mean Reversion)
7. C6: 60-Minute Time-Stop + Breakeven Trail at +0.75R (Anti-EOD_1515 rule)

Deducts 0.06% Zerodha MIS round-trip friction.
Splits dates 60% In-Sample / 40% Out-of-Sample.
Reports 95% Wilson CI on Win Rate and 95% CI on Expectancy E(R).
"""

import json
import math
import os
from collections import defaultdict
from pathlib import Path

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
OHLCV_1M_DIR = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_5m_1m_confirm.json"
FRICTION_PCT = 0.0006  # 0.06% Zerodha MIS round-trip


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n <= 0:
        return (0.0, 0.0)
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return (round(max(0.0, center - half) * 100, 2), round(min(1.0, center + half) * 100, 2))


def mean_ci(vals, z: float = 1.96):
    n = len(vals)
    if n <= 1:
        m = float(vals[0]) if n == 1 else 0.0
        return (round(m, 4), round(m, 4), round(m, 4))
    arr = np.array(vals, dtype=float)
    m = float(arr.mean())
    se = float(arr.std(ddof=1)) / math.sqrt(n)
    return (round(m, 4), round(m - z * se, 4), round(m + z * se, 4))


def summarize(trades):
    n = len(trades)
    if n == 0:
        return {"n": 0}
    r_vals = [t[0] for t in trades]
    wins = sum(1 for r in r_vals if r > 0)
    gw = sum(r for r in r_vals if r > 0)
    gl = abs(sum(r for r in r_vals if r < 0))
    pf = round(gw / gl, 3) if gl > 1e-9 else (99.0 if gw > 0 else 0.0)
    wr = round(wins / n * 100, 2)
    w_lo, w_hi = wilson_ci(wins, n)
    er, er_lo, er_hi = mean_ci(r_vals)
    tgt_pct = round(sum(1 for t in trades if t[1] == "TARGET") / n * 100, 1)
    sl_pct = round(sum(1 for t in trades if t[1] == "SL") / n * 100, 1)
    eod_pct = round(sum(1 for t in trades if t[1] == "EOD_1515") / n * 100, 1)
    t60_pct = round(sum(1 for t in trades if t[1] == "TIME_60M") / n * 100, 1)
    return {
        "n": n,
        "wins": wins,
        "wr_pct": wr,
        "wr_ci95": [w_lo, w_hi],
        "pf": pf,
        "e_r": er,
        "e_r_ci95": [er_lo, er_hi],
        "tgt_pct": tgt_pct,
        "sl_pct": sl_pct,
        "eod_pct": eod_pct,
        "time60_pct": t60_pct,
    }


def simulate_1m_exit(hi, lo, cl, mins, start_idx, end_idx, side, entry, sl, target, max_hold_mins=None, be_at_r=None):
    risk = abs(entry - sl)
    if risk <= 1e-6 or entry <= 0:
        return None
    cur_sl = sl
    exit_px = cl[start_idx]
    reason = "EOD_1515"
    start_m = mins[start_idx]
    for k in range(start_idx + 1, end_idx):
        m = mins[k]
        if m > 15 * 60 + 15:
            break
        h = hi[k]
        l = lo[k]
        c = cl[k]
        if side == 1:  # LONG
            if l <= cur_sl:
                exit_px, reason = cur_sl, "SL"
                break
            if h >= target:
                exit_px, reason = target, "TARGET"
                break
            if be_at_r is not None and h >= entry + be_at_r * risk and cur_sl < entry:
                cur_sl = entry
        else:  # SHORT
            if h >= cur_sl:
                exit_px, reason = cur_sl, "SL"
                break
            if l <= target:
                exit_px, reason = target, "TARGET"
                break
            if be_at_r is not None and l <= entry - be_at_r * risk and cur_sl > entry:
                cur_sl = entry
        if max_hold_mins is not None and (m - start_m) >= max_hold_mins:
            exit_px, reason = c, "TIME_60M"
            break
        exit_px = c
    raw_ret = (exit_px - entry) / entry if side == 1 else (entry - exit_px) / entry
    net_ret = raw_ret - FRICTION_PCT
    r_net = (net_ret * entry) / risk
    return (r_net, reason)


def main():
    with open(UNIVERSE_PATH, "rb") as f:
        uni = orjson.loads(f.read())
    symbols = [s["symbol"] if isinstance(s, dict) else str(s) for s in uni["stocks"]]
    print(f"Universe symbols: {len(symbols)}")

    # First pass on first available file to get trading dates for 60/40 split
    sample_dates = set()
    avail_files = []
    for sym in symbols:
        fp = OHLCV_1M_DIR / f"{sym}.json"
        if fp.exists():
            avail_files.append((sym, fp))
    print(f"Available 1m JSON files in universe: {len(avail_files)}")

    # Use Nifty/first 5 files to build sorted date list
    for _, fp in avail_files[:5]:
        d = orjson.loads(fp.read_bytes())
        for row in d.get("candles", []):
            sample_dates.add(row[0][:10])
    sorted_dates = sorted(sample_dates)
    split_idx = int(len(sorted_dates) * 0.60)
    split_date = sorted_dates[split_idx]
    print(f"Dates: {sorted_dates[0]} to {sorted_dates[-1]} ({len(sorted_dates)} days) | OOS >= {split_date}")

    configs = [
        "Base_5m1m_1.0R",
        "Base_5m1m_1.5R",
        "Base_5m1m_2.0R",
        "C1_1mDelta_Vol15_1.0R",
        "C1_1mDelta_Vol15_1.5R",
        "C2_1mAbsorb_Vol20_1.0R",
        "C2_1mAbsorb_Vol20_1.5R",
        "C3_1mCHoCH_1.0R",
        "C3_1mCHoCH_1.5R",
        "C4_5mWick50_1mDelta_1.0R",
        "C4_5mWick50_1mDelta_1.5R",
        "C5_VWAP_Ext03_TargetVWAP",
        "C6_1mDelta_60mTime_BE075_1.5R",
        "C6_1mCHoCH_60mTime_BE075_1.5R",
    ]
    results = {c: {"is": [], "oos": []} for c in configs}
    tod_results = {"Morning_0930_1130": {"is": [], "oos": []}, "Midday_1130_1330": {"is": [], "oos": []}, "Afternoon_1330_1445": {"is": [], "oos": []}}

    for idx_f, (sym, fp) in enumerate(avail_files):
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles", [])
            if len(candles) < 5000:
                continue
        except Exception:
            continue

        n = len(candles)
        dates = [c[0][:10] for c in candles]
        mins = np.array([int(c[0][11:13]) * 60 + int(c[0][14:16]) for c in candles], dtype=np.int32)
        op = np.array([c[1] for c in candles], dtype=np.float64)
        hi = np.array([c[2] for c in candles], dtype=np.float64)
        lo = np.array([c[3] for c in candles], dtype=np.float64)
        cl = np.array([c[4] for c in candles], dtype=np.float64)
        vol = np.array([c[5] for c in candles], dtype=np.float64)

        # Find day boundaries
        day_starts = [0]
        for i in range(1, n):
            if dates[i] != dates[i - 1]:
                day_starts.append(i)
        day_starts.append(n)

        for d_i in range(1, len(day_starts) - 1):
            ps, pe = day_starts[d_i - 1], day_starts[d_i]
            ds, de = day_starts[d_i], day_starts[d_i + 1]
            if pe - ps < 60 or de - ds < 60:
                continue
            cur_date = dates[ds]
            bucket = "oos" if cur_date >= split_date else "is"

            pdh = float(np.max(hi[ps:pe]))
            pdl = float(np.min(lo[ps:pe]))
            if pdh <= 0 or pdl <= 0 or pdh <= pdl:
                continue

            # Precompute cumulative VWAP & 20-bar 1m avg vol + ATR14(1m) for the day
            day_len = de - ds
            d_hi = hi[ds:de]
            d_lo = lo[ds:de]
            d_cl = cl[ds:de]
            d_op = op[ds:de]
            d_vol = vol[ds:de]
            d_mins = mins[ds:de]

            tp = (d_hi + d_lo + d_cl) / 3.0
            cum_pv = np.cumsum(tp * d_vol)
            cum_v = np.cumsum(d_vol)
            vwap = np.where(cum_v > 0, cum_pv / cum_v, d_cl)

            taken = set()
            # Scan 1m bars from 09:30 (570) to 14:45 (885)
            for j in range(15, day_len - 5):
                m = d_mins[j]
                if m < 570 or m > 885:
                    continue

                # 5m rolling window ending at j (last 5 1m bars) to detect 5m sweep context
                w5_hi = float(np.max(d_hi[j - 4:j + 1]))
                w5_lo = float(np.min(d_lo[j - 4:j + 1]))
                w5_op = float(d_op[j - 4])
                w5_cl = float(d_cl[j])
                w5_rng = w5_hi - w5_lo

                # 1m bar properties
                h1, l1, o1, c1 = float(d_hi[j]), float(d_lo[j]), float(d_op[j]), float(d_cl[j])
                rng1 = h1 - l1
                if rng1 <= 1e-6 or w5_rng <= 1e-6:
                    continue
                v20 = float(np.mean(d_vol[max(0, j - 20):j])) if j > 0 else 1.0
                rvol1 = float(d_vol[j]) / max(v20, 1.0)
                clv1 = (2.0 * c1 - h1 - l1) / rng1

                # ATR approximation (15-bar 1m range * sqrt(5) ~ 5m ATR)
                atr5 = float(np.mean(d_hi[j - 14:j + 1] - d_lo[j - 14:j + 1])) * 2.2

                side = 0
                sweep_ext = 0.0
                w5_wick = 0.0
                if w5_hi > pdh and c1 < pdh and (h1 > pdh or d_hi[j - 1] > pdh or d_hi[j - 2] > pdh):
                    side = -1  # SHORT
                    sweep_ext = w5_hi
                    w5_wick = (w5_hi - max(w5_op, w5_cl)) / w5_rng
                elif w5_lo < pdl and c1 > pdl and (l1 < pdl or d_lo[j - 1] < pdl or d_lo[j - 2] < pdl):
                    side = 1  # LONG
                    sweep_ext = w5_lo
                    w5_wick = (min(w5_op, w5_cl) - w5_lo) / w5_rng

                if side == 0:
                    continue

                sl = sweep_ext + 0.5 * atr5 if side == -1 else sweep_ext - 0.5 * atr5
                risk = abs(c1 - sl)
                if risk <= 1e-6 or risk / c1 > 0.025:
                    continue

                # Confirmation flags
                # C1: 1m Initiative Delta Proxy + Vol >= 1.5x
                c1_ok = (rvol1 >= 1.5) and ((side == -1 and clv1 <= -0.35) or (side == 1 and clv1 >= 0.35))

                # C2: Absorption on prior 1m bar (poke bar vol >= 2.0x + wick >= 40%) + current 1m closes back inside
                p_rng = float(d_hi[j - 1] - d_lo[j - 1])
                p_v20 = float(np.mean(d_vol[max(0, j - 21):j - 1])) if j > 1 else 1.0
                p_rvol = float(d_vol[j - 1]) / max(p_v20, 1.0)
                if p_rng > 1e-6:
                    p_wick = ((d_hi[j - 1] - max(d_op[j - 1], d_cl[j - 1])) / p_rng) if side == -1 else ((min(d_op[j - 1], d_cl[j - 1]) - d_lo[j - 1]) / p_rng)
                else:
                    p_wick = 0.0
                c2_ok = (p_rvol >= 2.0 and p_wick >= 0.40) and ((side == -1 and d_hi[j - 1] > pdh and c1 < pdh) or (side == 1 and d_lo[j - 1] < pdl and c1 > pdl))

                # C3: 1m CHoCH (current 1m close breaks prior 3-bar 1m low/high)
                c3_ok = (side == -1 and c1 < float(np.min(d_lo[j - 3:j]))) or (side == 1 and c1 > float(np.max(d_hi[j - 3:j])))

                # C4: 5m Wick >= 50% + 1m Delta + Vol >= 1.5x
                c4_ok = (w5_wick >= 0.50) and c1_ok

                # C5: VWAP extension >= 0.3%
                vw = float(vwap[j])
                c5_ok = (side == -1 and c1 > vw * 1.003) or (side == 1 and c1 < vw * 0.997)

                def record(cname, tgt, max_hold=None, be_r=None):
                    if cname in taken:
                        return
                    out = simulate_1m_exit(d_hi, d_lo, d_cl, d_mins, j, day_len, side, c1, sl, tgt, max_hold, be_r)
                    if out:
                        results[cname][bucket].append(out)
                        taken.add(cname)
                        if cname == "C3_1mCHoCH_1.5R":
                            if m < 690:
                                tod_results["Morning_0930_1130"][bucket].append(out)
                            elif m < 810:
                                tod_results["Midday_1130_1330"][bucket].append(out)
                            else:
                                tod_results["Afternoon_1330_1445"][bucket].append(out)

                record("Base_5m1m_1.0R", c1 + side * 1.0 * risk)
                record("Base_5m1m_1.5R", c1 + side * 1.5 * risk)
                record("Base_5m1m_2.0R", c1 + side * 2.0 * risk)
                if c1_ok:
                    record("C1_1mDelta_Vol15_1.0R", c1 + side * 1.0 * risk)
                    record("C1_1mDelta_Vol15_1.5R", c1 + side * 1.5 * risk)
                    record("C6_1mDelta_60mTime_BE075_1.5R", c1 + side * 1.5 * risk, max_hold=60, be_r=0.75)
                if c2_ok:
                    record("C2_1mAbsorb_Vol20_1.0R", c1 + side * 1.0 * risk)
                    record("C2_1mAbsorb_Vol20_1.5R", c1 + side * 1.5 * risk)
                if c3_ok:
                    record("C3_1mCHoCH_1.0R", c1 + side * 1.0 * risk)
                    record("C3_1mCHoCH_1.5R", c1 + side * 1.5 * risk)
                    record("C6_1mCHoCH_60mTime_BE075_1.5R", c1 + side * 1.5 * risk, max_hold=60, be_r=0.75)
                if c4_ok:
                    record("C4_5mWick50_1mDelta_1.0R", c1 + side * 1.0 * risk)
                    record("C4_5mWick50_1mDelta_1.5R", c1 + side * 1.5 * risk)
                if c5_ok:
                    record("C5_VWAP_Ext03_TargetVWAP", vw)

        if (idx_f + 1) % 200 == 0:
            print(f"Processed {idx_f + 1}/{len(avail_files)} stocks...", flush=True)

    summary = {
        "stocks_tested": len(avail_files),
        "total_days": len(sorted_dates),
        "split_date_oos": split_date,
        "friction_pct": round(FRICTION_PCT * 100, 3),
        "strategies": {},
        "time_of_day_C3_15R": {},
    }
    print("\n=== 5m + 1m CONFIRMATION BACKTEST (MIS 0.06% Friction) ===")
    for cname in configs:
        s_is = summarize(results[cname]["is"])
        s_oos = summarize(results[cname]["oos"])
        summary["strategies"][cname] = {"in_sample": s_is, "out_of_sample": s_oos}
        print(
            f"{cname:30s} | IS: n={s_is.get('n',0):5d} WR={s_is.get('wr_pct',0):5.1f}% PF={s_is.get('pf',0):5.2f} E(R)={s_is.get('e_r',0):+6.3f} EOD={s_is.get('eod_pct',0):4.1f}% "
            f"| OOS: n={s_oos.get('n',0):5d} WR={s_oos.get('wr_pct',0):5.1f}% PF={s_oos.get('pf',0):5.2f} E(R)={s_oos.get('e_r',0):+6.3f} EOD={s_oos.get('eod_pct',0):4.1f}%"
        )

    print("\n=== TIME OF DAY (C3_1mCHoCH_1.5R) ===")
    for tname, buckets in tod_results.items():
        s_is = summarize(buckets["is"])
        s_oos = summarize(buckets["oos"])
        summary["time_of_day_C3_15R"][tname] = {"in_sample": s_is, "out_of_sample": s_oos}
        print(
            f"{tname:22s} | IS: n={s_is.get('n',0):5d} WR={s_is.get('wr_pct',0):5.1f}% PF={s_is.get('pf',0):5.2f} "
            f"| OOS: n={s_oos.get('n',0):5d} WR={s_oos.get('wr_pct',0):5.1f}% PF={s_oos.get('pf',0):5.2f}"
        )

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
