"""
Breakout Gap vs. Support/Breakdown Gap: 09:15 -> 09:30, 10:00, and 15:15 EOD
============================================================================
Across 995 NSE stocks (337 days, |gap| 3%-10%).
Shows % that CONTINUED (with gap) vs REVERSED (against gap) from 09:15 open
at 09:30 (15m), 10:00 (45m), and 15:15 (Full Day EOD).
"""

import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
OHLCV_1M_DIR = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_gap_horizons.json"


def main():
    uni = orjson.loads(UNIVERSE_PATH.read_bytes())
    symbols = [s["symbol"] if isinstance(s, dict) else str(s) for s in uni["stocks"]]
    avail_files = [(sym, OHLCV_1M_DIR / f"{sym}.json") for sym in symbols if (OHLCV_1M_DIR / f"{sym}.json").exists()]
    print(f"Available files: {len(avail_files)}", flush=True)

    res = defaultdict(lambda: {"30": [], "60": [], "eod": []})

    for idx_f, (sym, fp) in enumerate(avail_files):
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles", [])
            if len(candles) < 5000:
                continue
        except Exception:
            continue

        days = []
        cur_date = None
        dh, dl, dc = 0.0, 1e18, 0.0
        o915, c930, c1000, c1515 = 0.0, 0.0, 0.0, 0.0
        for c in candles:
            ts = c[0]
            dt = ts[:10]
            if dt != cur_date:
                if cur_date is not None:
                    days.append((cur_date, dh, dl, dc, o915, c930, c1000, c1515))
                cur_date = dt
                dh, dl, dc = float(c[2]), float(c[3]), float(c[4])
                o915 = c930 = c1000 = c1515 = 0.0
            else:
                if c[2] > dh: dh = float(c[2])
                if c[3] < dl: dl = float(c[3])
                dc = float(c[4])
            m = int(ts[11:13]) * 60 + int(ts[14:16])
            if m == 555:
                o915 = float(c[1])
            if 555 <= m <= 569:
                c930 = float(c[4])
            if 555 <= m <= 599:
                c1000 = float(c[4])
            if 555 <= m <= 915:
                c1515 = float(c[4])
        if cur_date is not None:
            days.append((cur_date, dh, dl, dc, o915, c930, c1000, c1515))

        if len(days) < 55:
            continue

        hi_arr = np.array([x[1] for x in days], dtype=np.float64)
        lo_arr = np.array([x[2] for x in days], dtype=np.float64)
        cl_arr = np.array([x[3] for x in days], dtype=np.float64)

        for di in range(51, len(days)):
            _, _, _, _, o15, c30, c60, ceod = days[di]
            if o15 <= 0 or c30 <= 0 or c60 <= 0 or ceod <= 0:
                continue
            p_c = float(cl_arr[di - 1])
            if p_c <= 0:
                continue
            gap = (o15 - p_c) / p_c
            if not (0.03 <= abs(gap) <= 0.10):
                continue

            hi20 = float(np.max(hi_arr[di - 20:di]))
            lo20 = float(np.min(lo_arr[di - 20:di]))
            ma20 = float(np.mean(cl_arr[di - 20:di]))
            base10_hi = float(np.max(hi_arr[di - 10:di]))
            base10_lo = float(np.min(lo_arr[di - 10:di]))

            # Positive = CONTINUED in gap direction; Negative = REVERSED against gap
            sgn = 1.0 if gap > 0 else -1.0
            m30 = sgn * (c30 - o15) / o15
            m60 = sgn * (c60 - o15) / o15
            meod = sgn * (ceod - o15) / o15

            def add(k):
                res[k]["30"].append(m30)
                res[k]["60"].append(m60)
                res[k]["eod"].append(meod)

            if gap > 0:
                add("GUp_All_3to10%")
                if o15 > hi20:
                    add("GUp_Breakout20dH")
                if o15 > hi20 and (base10_hi - base10_lo) / base10_lo <= 0.08:
                    add("GUp_TightBaseBO")
                if p_c < ma20:
                    add("GUp_BelowMA20")
            else:
                add("GDn_All_3to10%")
                if o15 < lo20:
                    add("GDn_Breakdown20dL")
                if p_c > ma20:
                    add("GDn_AboveMA20")

        if (idx_f + 1) % 250 == 0:
            print(f"Processed {idx_f + 1}/{len(avail_files)} stocks...", flush=True)

    out = {}
    print("\n=== FROM 09:15 OPEN: CONTINUE % vs REVERSE % (09:30, 10:00, 15:15 EOD) ===")
    for k in ["GUp_All_3to10%", "GUp_Breakout20dH", "GUp_TightBaseBO", "GUp_BelowMA20",
              "GDn_All_3to10%", "GDn_Breakdown20dL", "GDn_AboveMA20"]:
        row = {"n": len(res[k]["30"])}
        for hk, hlbl in [("30", "09:30"), ("60", "10:00"), ("eod", "15:15")]:
            arr = np.array(res[k][hk], dtype=float)
            row[hlbl] = {
                "continued_pct": round(float(np.mean(arr > 0)) * 100, 1),
                "reversed_pct": round(float(np.mean(arr < 0)) * 100, 1),
                "avg_move_with_gap_pct": round(float(arr.mean()) * 100, 2),
            }
        out[k] = row
        print(
            f"{k:20s} (n={row['n']:4d}) | "
            f"@09:30 Cont={row['09:30']['continued_pct']:4.1f}% Rev={row['09:30']['reversed_pct']:4.1f}% ({row['09:30']['avg_move_with_gap_pct']:+.2f}%) | "
            f"@10:00 Cont={row['10:00']['continued_pct']:4.1f}% Rev={row['10:00']['reversed_pct']:4.1f}% ({row['10:00']['avg_move_with_gap_pct']:+.2f}%) | "
            f"@15:15 Cont={row['15:15']['continued_pct']:4.1f}% Rev={row['15:15']['reversed_pct']:4.1f}% ({row['15:15']['avg_move_with_gap_pct']:+.2f}%)"
        )

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
