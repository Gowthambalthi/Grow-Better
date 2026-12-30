"""
scripts/backtest_swing_52w_htf_sweeps.py
----------------------------------------
Full-universe (~1,000 liquid NSE stocks | 2023-09-18 .. 2026-12-28 | 0.28% delivery cost)
backtest of multi-day / HTF Swing Liquidity Sweeps vs Breakouts:

  1. 52W (252D) High Sweep / Fakeout SHORT (wick>=50% & close<52W high)  [Hold 10D, 15D, 20D]
  2. 52W (252D) High Breakout LONG (close > 52W high, vol>=1.5x)          [Hold 10D, 15D, 20D]
  3. 52W (252D) Low Spring / Sweep LONG (wick>=50% & close>52W low)       [Hold 10D, 15D, 20D]
  4. 120D High Sweep SHORT (wick>=50%, close<120D high)                   [Hold 10D, 15D, 20D]
  5. 120D Low Spring LONG (wick>=50%, close>120D low, vol>=1.3x)          [Hold 10D, 15D, 20D]
  6. 60D High Sweep SHORT (wick>=50%, close<60D high, vol>=1.3x)          [Hold 10D, 15D]
  7. 60D Low Spring LONG (wick>=50%, close>60D low, vol>=1.3x)            [Hold 10D, 15D]
  8. 20D Low Sweep in Uptrend LONG (close>EMA200, wick>=50%, close>20D L) [Hold 10D, 15D, 20D]

Strict rigor: IS <= 2025-06-30 vs OOS >= 2025-07-01, 95% Wilson CI, 95% CI on net %,
Top-5-winners-removed PF (noT5), yearly PF (2024/2025/2026).
"""

import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path
import numpy as np

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
DELIVERY_COST = 0.0028
IS_END = "2025-06-30"
OOS_START = "2025-07-01"


def wilson_ci(wins, n, z=1.96):
    if n <= 0:
        return 0.0, 0.0
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / denom
    return max(0.0, (center - half) * 100.0), min(100.0, (center + half) * 100.0)


def mean_ci(vals, z=1.96):
    n = len(vals)
    if n <= 1:
        m = vals[0] if n == 1 else 0.0
        return m, m, m
    arr = np.asarray(vals, dtype=float)
    m = float(np.mean(arr))
    se = float(np.std(arr, ddof=1) / math.sqrt(n))
    return m, m - z * se, m + z * se


def pf_of(vals):
    gw = sum(x for x in vals if x > 0)
    gl = abs(sum(x for x in vals if x < 0))
    return (gw / gl) if gl > 0 else 0.0


def pf_drop_top5(vals):
    if len(vals) <= 10:
        return 0.0
    trimmed = sorted(vals, reverse=True)[5:]
    return pf_of(trimmed)


def main():
    t0 = time.time()
    u_raw = json.loads((ROOT / "data" / "universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    universe = [x["symbol"] if isinstance(x, dict) else str(x) for x in u_list]
    d3y = ROOT / "data" / "ohlcv_3y"
    syms = [s for s in universe if (d3y / f"{s}.json").exists()]
    print(f"Testing 52W & HTF Swing Liquidity Sweeps across {len(syms)} liquid NSE stocks (3Y daily, 0.28% cost)...", flush=True)

    buckets = defaultdict(list)

    for sym in syms:
        try:
            raw = json.loads((d3y / f"{sym}.json").read_text(encoding="utf-8"))
            cands = raw.get("candles", raw) if isinstance(raw, dict) else raw
            if len(cands) < 280:
                continue
        except Exception:
            continue

        dates = [str(x[0])[:10] for x in cands]
        opens = np.array([float(x[1]) for x in cands], dtype=float)
        highs = np.array([float(x[2]) for x in cands], dtype=float)
        lows = np.array([float(x[3]) for x in cands], dtype=float)
        closes = np.array([float(x[4]) for x in cands], dtype=float)
        vols = np.array([float(x[5] or 0.0) for x in cands], dtype=float)
        n = len(closes)

        # EMA200
        ema200 = np.empty(n, dtype=float)
        alpha = 2.0 / 201.0
        ema200[0] = closes[0]
        for i in range(1, n):
            ema200[i] = alpha * closes[i] + (1.0 - alpha) * ema200[i - 1]

        # Track last trigger per bucket to avoid overlapping duplicate signals (cooldown 10 bars)
        last_idx = {}

        def _rec(bname, i, hold, side):
            if i + 1 + hold >= n:
                return
            if i - last_idx.get(bname, -999) < 10:
                return
            ep = opens[i + 1]
            ex = closes[i + 1 + hold]
            if ep <= 0 or ex <= 0:
                return
            raw_r = ((ex - ep) / ep) if side == "LONG" else ((ep - ex) / ep)
            net_r = raw_r - DELIVERY_COST
            buckets[bname].append((dates[i], net_r * 100.0))
            last_idx[bname] = i

        for i in range(253, n - 22):
            o, h, l, c, v = opens[i], highs[i], lows[i], closes[i], vols[i]
            rng = h - l
            if rng <= 0 or c <= 0 or v <= 0:
                continue
            v20 = float(np.mean(vols[i - 20:i]))
            if v20 <= 0:
                continue
            vr = v / v20
            hi_w = (h - max(o, c)) / rng
            lo_w = (min(o, c) - l) / rng

            h252 = float(np.max(highs[i - 252:i]))
            l252 = float(np.min(lows[i - 252:i]))
            h120 = float(np.max(highs[i - 120:i]))
            l120 = float(np.min(lows[i - 120:i]))
            h60 = float(np.max(highs[i - 60:i]))
            l60 = float(np.min(lows[i - 60:i]))
            l20 = float(np.min(lows[i - 20:i]))

            # 1. 52W High Sweep / Fakeout SHORT
            if h > h252 and c < h252 and hi_w >= 0.50:
                for hd in (10, 15, 20):
                    _rec(f"1_52W_Hi_Sweep_S_h{hd}", i, hd, "SHORT")
                if vr >= 1.5:
                    _rec("1b_52W_Hi_Sweep_RV1.5_S_h15", i, 15, "SHORT")

            # 2. 52W High Breakout LONG (vol >= 1.5x)
            if c > h252 and closes[i - 1] <= h252 and vr >= 1.5:
                for hd in (10, 15, 20):
                    _rec(f"2_52W_Hi_BO_RV1.5_L_h{hd}", i, hd, "LONG")

            # 3. 52W Low Spring / Sweep LONG
            if l < l252 and c > l252 and lo_w >= 0.50:
                for hd in (10, 15, 20):
                    _rec(f"3_52W_Lo_Spring_L_h{hd}", i, hd, "LONG")
                if vr >= 1.5:
                    _rec("3b_52W_Lo_Spring_RV1.5_L_h15", i, 15, "LONG")

            # 4. 120D High Sweep SHORT
            if h > h120 and c < h120 and hi_w >= 0.50 and vr >= 1.3:
                for hd in (10, 15, 20):
                    _rec(f"4_120D_Hi_Sweep_S_h{hd}", i, hd, "SHORT")

            # 5. 120D Low Spring LONG
            if l < l120 and c > l120 and lo_w >= 0.50 and vr >= 1.3:
                for hd in (10, 15, 20):
                    _rec(f"5_120D_Lo_Spring_L_h{hd}", i, hd, "LONG")

            # 6. 60D High Sweep SHORT
            if h > h60 and c < h60 and hi_w >= 0.50 and vr >= 1.3:
                _rec("6_60D_Hi_Sweep_S_h10", i, 10, "SHORT")
                _rec("6_60D_Hi_Sweep_S_h15", i, 15, "SHORT")

            # 7. 60D Low Spring LONG
            if l < l60 and c > l60 and lo_w >= 0.50 and vr >= 1.3:
                _rec("7_60D_Lo_Spring_L_h10", i, 10, "LONG")
                _rec("7_60D_Lo_Spring_L_h15", i, 15, "LONG")

            # 8. 20D Low Sweep in EMA200 Uptrend LONG
            if c > ema200[i] and l < l20 and c > l20 and lo_w >= 0.50:
                for hd in (10, 15, 20):
                    _rec(f"8_20D_Lo_Uptrend_L_h{hd}", i, hd, "LONG")

    order = [
        "1_52W_Hi_Sweep_S_h10", "1_52W_Hi_Sweep_S_h15", "1_52W_Hi_Sweep_S_h20", "1b_52W_Hi_Sweep_RV1.5_S_h15",
        "2_52W_Hi_BO_RV1.5_L_h10", "2_52W_Hi_BO_RV1.5_L_h15", "2_52W_Hi_BO_RV1.5_L_h20",
        "3_52W_Lo_Spring_L_h10", "3_52W_Lo_Spring_L_h15", "3_52W_Lo_Spring_L_h20", "3b_52W_Lo_Spring_RV1.5_L_h15",
        "4_120D_Hi_Sweep_S_h10", "4_120D_Hi_Sweep_S_h15", "4_120D_Hi_Sweep_S_h20",
        "5_120D_Lo_Spring_L_h10", "5_120D_Lo_Spring_L_h15", "5_120D_Lo_Spring_L_h20",
        "6_60D_Hi_Sweep_S_h10", "6_60D_Hi_Sweep_S_h15",
        "7_60D_Lo_Spring_L_h10", "7_60D_Lo_Spring_L_h15",
        "8_20D_Lo_Uptrend_L_h10", "8_20D_Lo_Uptrend_L_h15", "8_20D_Lo_Uptrend_L_h20",
    ]

    print(f"\n=== 52W & HTF SWING LIQUIDITY SWEEPS ({len(syms)} NSE stocks | 3Y Daily | 0.28% Delivery Cost) ===")
    print(f"{'Strategy':<30} | {'n':>5} | {'WR [95% CI]':>19} | {'PF':>5} | {'noT5':>5} | {'AvgNet% [95% CI]':>21} | {'IS PF':>5} | {'OOS PF':>6} | {'2024/2025/2026 PF'}")
    print("-" * 144)
    out_rows = []
    for k in order:
        trs = buckets[k]
        if not trs:
            print(f"{k:<30} |     0 |")
            continue
        vals = [v for _, v in trs]
        is_v = [v for d, v in trs if d <= IS_END]
        oo_v = [v for d, v in trs if d >= OOS_START]
        wins = sum(1 for v in vals if v > 0)
        wl, wh = wilson_ci(wins, len(vals))
        m, ml, mh = mean_ci(vals)
        pf_all = pf_of(vals)
        pf_nt5 = pf_drop_top5(vals)
        pf_is = pf_of(is_v)
        pf_oo = pf_of(oo_v)
        y_pfs = {}
        for yr in ("2024", "2025", "2026"):
            yv = [v for d, v in trs if d.startswith(yr)]
            y_pfs[yr] = round(pf_of(yv), 2) if yv else 0.0
        print(
            f"{k:<30} | {len(vals):5d} | {wins/len(vals)*100:4.1f}% [{wl:4.1f}..{wh:4.1f}] | "
            f"{pf_all:5.2f} | {pf_nt5:5.2f} | {m:+5.2f}% [{ml:+.2f}..{mh:+.2f}] | "
            f"{pf_is:5.2f} | {pf_oo:6.2f} | {y_pfs['2024']:.2f} / {y_pfs['2025']:.2f} / {y_pfs['2026']:.2f}"
        )
        out_rows.append({
            "strategy": k, "n": len(vals), "wr": round(wins / len(vals) * 100, 2),
            "pf": round(pf_all, 3), "no_top5_pf": round(pf_nt5, 3),
            "avg_net_pct": round(m, 3), "avg_net_ci": [round(ml, 3), round(mh, 3)],
            "is_pf": round(pf_is, 3), "oos_pf": round(pf_oo, 3), "yearly_pf": y_pfs,
        })

    (ROOT / "data" / "backtest_swing_52w_htf_sweeps.json").write_text(json.dumps({
        "universe_size": len(syms),
        "cost_round_trip": DELIVERY_COST,
        "is_end": IS_END,
        "oos_start": OOS_START,
        "results": out_rows,
    }, indent=2), encoding="utf-8")
    print(f"\nSaved to data/backtest_swing_52w_htf_sweeps.json ({time.time() - t0:.1f}s)")


if __name__ == "__main__":
    main()
