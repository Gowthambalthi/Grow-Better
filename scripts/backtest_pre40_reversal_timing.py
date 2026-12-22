"""
Pre-Open Reversal Timing Analysis for Gaps >= 3% (Excludes 0% to 3%)
===================================================================
Across 995 liquid NSE stocks (337 days, 2025-05-28 to 2026-10-05).
Strictly excludes |gap| < 3.0%.
For each bucket (3-5%, 5-7%, 7-10%, 10-15%) and GapUp vs GapDn:
  - % reversed at 09:20, 09:25, 09:30, 09:35, 09:40, 10:00
  - Average Fade Return % at each exit time (with 2% SL, 0.06% MIS friction)
  - Exact minute (09:16..10:00) where max favorable reversal occurs most often (median/mode peak minute)
"""

import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
OHLCV_1M_DIR = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_pre40_reversal_timing.json"
FRICTION_PCT = 0.0006


def summarize_timing(items):
    n = len(items)
    if n == 0:
        return {"n": 0}
    out = {"n": n}
    for t_lbl in ("09:20", "09:25", "09:30", "09:35", "09:40", "10:00"):
        rev_ok = sum(1 for x in items if x["raw"][t_lbl] > 0)
        rets = np.array([x["fade"][t_lbl] for x in items], dtype=float)
        out[t_lbl] = {
            "rev_pct": round(rev_ok / n * 100, 1),
            "avg_pct": round(float(rets.mean()) * 100, 3),
        }
    peak_mins = [x["peak_min"] for x in items]
    med_m = int(np.median(peak_mins))
    out["median_peak_time"] = f"{med_m // 60:02d}:{med_m % 60:02d}"
    # Distribution of peak reversal time
    b_16_20 = sum(1 for m in peak_mins if m <= 559)
    b_20_25 = sum(1 for m in peak_mins if 560 <= m <= 564)
    b_25_30 = sum(1 for m in peak_mins if 565 <= m <= 569)
    b_30_40 = sum(1 for m in peak_mins if 570 <= m <= 579)
    b_40_60 = sum(1 for m in peak_mins if m >= 580)
    out["peak_window_pct"] = {
        "09:15-09:20": round(b_16_20 / n * 100, 1),
        "09:20-09:25": round(b_20_25 / n * 100, 1),
        "09:25-09:30": round(b_25_30 / n * 100, 1),
        "09:30-09:40": round(b_30_40 / n * 100, 1),
        "09:40-10:00": round(b_40_60 / n * 100, 1),
    }
    return out


def main():
    uni = orjson.loads(UNIVERSE_PATH.read_bytes())
    symbols = [s["symbol"] if isinstance(s, dict) else str(s) for s in uni["stocks"]]
    avail_files = [(sym, OHLCV_1M_DIR / f"{sym}.json") for sym in symbols if (OHLCV_1M_DIR / f"{sym}.json").exists()]
    print(f"Available files: {len(avail_files)}", flush=True)

    buckets = defaultdict(list)
    checkpoints = {"09:20": 559, "09:25": 564, "09:30": 569, "09:35": 574, "09:40": 579, "10:00": 599}

    for idx_f, (sym, fp) in enumerate(avail_files):
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles", [])
            if len(candles) < 5000:
                continue
        except Exception:
            continue

        cur_date = None
        prev_c = 0.0
        last_c = 0.0
        bars = {}

        def flush(p_c, db):
            if p_c <= 0 or 555 not in db:
                return
            o915 = db[555][0]
            gap = (o915 - p_c) / p_c
            ag = abs(gap)
            # Exclude 0% to 3%
            if not (0.03 <= ag <= 0.15):
                return
            side = -1 if gap > 0 else 1
            sl = o915 * (1.02 if side == -1 else 0.98)

            raw_d = {}
            fade_d = {}
            sl_hit = False
            last_px = o915
            best_fav = -999.0
            best_min = 555
            sorted_ms = sorted(db.keys())
            m_ptr = 0
            for lbl, end_m in checkpoints.items():
                while m_ptr < len(sorted_ms) and sorted_ms[m_ptr] <= end_m:
                    m = sorted_ms[m_ptr]
                    _, h, l_, c_ = db[m]
                    if not sl_hit:
                        if (side == -1 and h >= sl) or (side == 1 and l_ <= sl):
                            sl_hit = True
                            last_px = sl
                        else:
                            last_px = c_
                    fav = (o915 - l_) / o915 if side == -1 else (h - o915) / o915
                    if fav > best_fav:
                        best_fav = fav
                        best_min = m
                    m_ptr += 1
                c_at = db[max((m for m in sorted_ms if m <= end_m), default=555)][3]
                raw_d[lbl] = ((o915 - c_at) / o915) if side == -1 else ((c_at - o915) / o915)
                fade_d[lbl] = (((o915 - last_px) / o915) if side == -1 else ((last_px - o915) / o915)) - FRICTION_PCT

            if ag < 0.05:
                gk = "Gap_3_to_5%"
            elif ag < 0.07:
                gk = "Gap_5_to_7%"
            elif ag < 0.10:
                gk = "Gap_7_to_10%"
            else:
                gk = "Gap_10_to_15%"

            rec = {"raw": raw_d, "fade": fade_d, "peak_min": best_min}
            buckets[gk].append(rec)
            buckets[("GapUp_" if gap > 0 else "GapDn_") + gk].append(rec)

        for c in candles:
            ts = c[0]
            dt = ts[:10]
            if dt != cur_date:
                if cur_date is not None:
                    flush(prev_c, bars)
                    prev_c = last_c
                cur_date = dt
                bars = {}
            m = int(ts[11:13]) * 60 + int(ts[14:16])
            if 555 <= m <= 599:
                bars[m] = (float(c[1]), float(c[2]), float(c[3]), float(c[4]))
            last_c = float(c[4])
        if cur_date is not None:
            flush(prev_c, bars)

        if (idx_f + 1) % 250 == 0:
            print(f"Processed {idx_f + 1}/{len(avail_files)} stocks...", flush=True)

    out = {}
    print("\n=== REVERSAL TIMING FOR GAPS >= 3% (Excludes 0-3%) ===")
    for k in ["Gap_3_to_5%", "Gap_5_to_7%", "Gap_7_to_10%", "Gap_10_to_15%",
              "GapUp_Gap_3_to_5%", "GapUp_Gap_5_to_7%", "GapUp_Gap_7_to_10%",
              "GapDn_Gap_3_to_5%", "GapDn_Gap_5_to_7%", "GapDn_Gap_7_to_10%"]:
        s = summarize_timing(buckets[k])
        out[k] = s
        if s["n"] == 0:
            continue
        print(
            f"{k:20s} | n={s['n']:4d} | MedPeak={s['median_peak_time']} | "
            f"Rev@9:20={s['09:20']['rev_pct']:4.1f}%({s['09:20']['avg_pct']:+.2f}%) | "
            f"@9:25={s['09:25']['rev_pct']:4.1f}%({s['09:25']['avg_pct']:+.2f}%) | "
            f"@9:30={s['09:30']['rev_pct']:4.1f}%({s['09:30']['avg_pct']:+.2f}%) | "
            f"@9:40={s['09:40']['rev_pct']:4.1f}%({s['09:40']['avg_pct']:+.2f}%) | "
            f"@10:00={s['10:00']['rev_pct']:4.1f}%({s['10:00']['avg_pct']:+.2f}%)"
        )

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
