"""
Technical Drivers Behind Gap Ups & Gap Downs (>= 3%, 09:15 -> 09:30)
====================================================================
Across 995 liquid NSE stocks (337 days, 2025-05-28 to 2026-10-05).
Tests which technical structure drives Reversal vs Continuation:
  For Gap Ups (+3% to +10%):
    1. GUp_Breakout20dH: Open > 20-day High (Breakout Gap)
    2. GUp_TightBaseBO: 10-day range <= 8% AND Open > 20-day High (Base Breakout)
    3. GUp_BelowMA20: PrevClose < Daily MA20 (Dead-Cat Bounce into Resistance)
    4. GUp_Overextended5d: Prior 5-day gain >= +8% AND Gap Up (Exhaustion Gap)
  For Gap Downs (-3% to -10%):
    1. GDn_AboveMA20: PrevClose > Daily MA20 (Uptrend Dip / Support Bounce)
    2. GDn_NearMA50: Open within ±2% of Daily MA50 (Moving Average Support Bounce)
    3. GDn_Breakdown20dL: Open < 20-day Low (Fresh Breakdown)
    4. GDn_Oversold5d: Prior 5-day drop <= -8% AND Gap Down (Panic Exhaustion)
"""

import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
OHLCV_1M_DIR = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_gap_technical_drivers.json"
FRICTION_PCT = 0.0006


def summarize(items):
    n = len(items)
    if n == 0:
        return {"n": 0}
    rev = sum(1 for x in items if x["rev_raw"] > 0)
    cont = sum(1 for x in items if x["rev_raw"] < 0)
    fade = np.array([x["fade_ret"] for x in items], dtype=float)
    gw = float(np.sum(fade[fade > 0]))
    gl = float(np.abs(np.sum(fade[fade < 0])))
    pf = round(gw / gl, 2) if gl > 1e-9 else 0.0
    return {
        "n": n,
        "reversed_pct": round(rev / n * 100, 1),
        "continued_pct": round(cont / n * 100, 1),
        "fade_pf_2sl": pf,
        "fade_avg_pct": round(float(fade.mean()) * 100, 3),
    }


def main():
    uni = orjson.loads(UNIVERSE_PATH.read_bytes())
    symbols = [s["symbol"] if isinstance(s, dict) else str(s) for s in uni["stocks"]]
    avail_files = [(sym, OHLCV_1M_DIR / f"{sym}.json") for sym in symbols if (OHLCV_1M_DIR / f"{sym}.json").exists()]
    print(f"Available files: {len(avail_files)}", flush=True)

    res = defaultdict(list)

    for idx_f, (sym, fp) in enumerate(avail_files):
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles", [])
            if len(candles) < 5000:
                continue
        except Exception:
            continue

        days = []  # (dt, h, l, c, bars_915_930)
        cur_date = None
        dh, dl, dc = 0.0, 1e18, 0.0
        bars = {}
        for c in candles:
            ts = c[0]
            dt = ts[:10]
            if dt != cur_date:
                if cur_date is not None:
                    days.append((cur_date, dh, dl, dc, bars))
                cur_date = dt
                dh, dl, dc = float(c[2]), float(c[3]), float(c[4])
                bars = {}
            else:
                if c[2] > dh: dh = float(c[2])
                if c[3] < dl: dl = float(c[3])
                dc = float(c[4])
            m = int(ts[11:13]) * 60 + int(ts[14:16])
            if 555 <= m <= 569:
                bars[m] = (float(c[1]), float(c[2]), float(c[3]), float(c[4]))
        if cur_date is not None:
            days.append((cur_date, dh, dl, dc, bars))

        if len(days) < 55:
            continue

        hi_arr = np.array([x[1] for x in days], dtype=np.float64)
        lo_arr = np.array([x[2] for x in days], dtype=np.float64)
        cl_arr = np.array([x[3] for x in days], dtype=np.float64)

        for di in range(51, len(days)):
            _, _, _, _, db = days[di]
            if 555 not in db:
                continue
            p_c = float(cl_arr[di - 1])
            c_5d = float(cl_arr[di - 6])
            if p_c <= 0 or c_5d <= 0:
                continue
            o915 = db[555][0]
            gap = (o915 - p_c) / p_c
            if not (0.03 <= abs(gap) <= 0.10):
                continue

            ma20 = float(np.mean(cl_arr[di - 20:di]))
            ma50 = float(np.mean(cl_arr[di - 50:di]))
            hi20 = float(np.max(hi_arr[di - 20:di]))
            lo20 = float(np.min(lo_arr[di - 20:di]))
            base10_hi = float(np.max(hi_arr[di - 10:di]))
            base10_lo = float(np.min(lo_arr[di - 10:di]))
            ret5d = (p_c - c_5d) / c_5d

            side = -1 if gap > 0 else 1
            last_m = max(db.keys())
            c930 = db[last_m][3]
            rev_raw = (o915 - c930) / o915 if gap > 0 else (c930 - o915) / o915
            sl = o915 * (1.02 if side == -1 else 0.98)
            ex = o915
            for m in sorted(db.keys()):
                _, h, l_, c_ = db[m]
                if (side == -1 and h >= sl) or (side == 1 and l_ <= sl):
                    ex = sl; break
                ex = c_
            fade_ret = ((o915 - ex) / o915 if side == -1 else (ex - o915) / o915) - FRICTION_PCT
            rec = {"rev_raw": rev_raw, "fade_ret": fade_ret}

            if gap > 0:
                res["GUp_All_3to10%"].append(rec)
                if o915 > hi20:
                    res["GUp_Breakout20dH"].append(rec)
                if o915 > hi20 and (base10_hi - base10_lo) / base10_lo <= 0.08:
                    res["GUp_TightBaseBO"].append(rec)
                if p_c < ma20:
                    res["GUp_BelowMA20"].append(rec)
                if ret5d >= 0.08:
                    res["GUp_Overextended5d"].append(rec)
            else:
                res["GDn_All_3to10%"].append(rec)
                if p_c > ma20:
                    res["GDn_AboveMA20"].append(rec)
                if abs(o915 - ma50) / ma50 <= 0.02:
                    res["GDn_NearMA50_Support"].append(rec)
                if o915 < lo20:
                    res["GDn_Breakdown20dL"].append(rec)
                if ret5d <= -0.08:
                    res["GDn_Oversold5d"].append(rec)

        if (idx_f + 1) % 250 == 0:
            print(f"Processed {idx_f + 1}/{len(avail_files)} stocks...", flush=True)

    out = {}
    print("\n=== TECHNICAL DRIVERS OF GAP UP & GAP DOWN (09:15 -> 09:30) ===")
    for k in ["GUp_All_3to10%", "GUp_Breakout20dH", "GUp_TightBaseBO", "GUp_BelowMA20", "GUp_Overextended5d",
              "GDn_All_3to10%", "GDn_AboveMA20", "GDn_NearMA50_Support", "GDn_Breakdown20dL", "GDn_Oversold5d"]:
        s = summarize(res[k])
        out[k] = s
        print(f"{k:22s} | n={s.get('n',0):4d} | Reversed={s.get('reversed_pct',0):5.1f}% | Continued={s.get('continued_pct',0):5.1f}% | FadePF={s.get('fade_pf_2sl',0):5.2f} Avg={s.get('fade_avg_pct',0):+6.3f}%")

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
