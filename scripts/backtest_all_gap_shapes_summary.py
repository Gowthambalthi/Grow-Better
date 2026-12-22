"""
Complete Technical Gap Shapes Summary (3%-10%, 09:15 -> 09:30)
==============================================================
Across 995 NSE stocks (337 days). Checks Support Bounce (near 20d/50d Low),
MA200 Trend vs Counter-Trend, and Prior-Day Candle (Red vs Green).
"""

import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
OHLCV_1M_DIR = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_gap_all_tech_summary.json"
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
    return {"n": n, "reversed_pct": round(rev / n * 100, 1), "continued_pct": round(cont / n * 100, 1), "fade_pf_2sl": pf, "fade_avg_pct": round(float(fade.mean()) * 100, 3)}


def main():
    uni = orjson.loads(UNIVERSE_PATH.read_bytes())
    symbols = [s["symbol"] if isinstance(s, dict) else str(s) for s in uni["stocks"]]
    avail_files = [(sym, OHLCV_1M_DIR / f"{sym}.json") for sym in symbols if (OHLCV_1M_DIR / f"{sym}.json").exists()]
    res = defaultdict(list)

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
        dh, dl, dc, do = 0.0, 1e18, 0.0, 0.0
        bars = {}
        for c in candles:
            ts = c[0]; dt = ts[:10]
            if dt != cur_date:
                if cur_date is not None:
                    days.append((cur_date, do, dh, dl, dc, bars))
                cur_date = dt
                do, dh, dl, dc = float(c[1]), float(c[2]), float(c[3]), float(c[4])
                bars = {}
            else:
                if c[2] > dh: dh = float(c[2])
                if c[3] < dl: dl = float(c[3])
                dc = float(c[4])
            m = int(ts[11:13]) * 60 + int(ts[14:16])
            if 555 <= m <= 569:
                bars[m] = (float(c[1]), float(c[2]), float(c[3]), float(c[4]))
        if cur_date is not None:
            days.append((cur_date, do, dh, dl, dc, bars))

        if len(days) < 205:
            continue

        hi_arr = np.array([x[2] for x in days], dtype=np.float64)
        lo_arr = np.array([x[3] for x in days], dtype=np.float64)
        cl_arr = np.array([x[4] for x in days], dtype=np.float64)
        op_arr = np.array([x[1] for x in days], dtype=np.float64)

        for di in range(201, len(days)):
            _, _, _, _, _, db = days[di]
            if 555 not in db:
                continue
            p_c = float(cl_arr[di - 1]); p_o = float(op_arr[di - 1])
            if p_c <= 0:
                continue
            o915 = db[555][0]
            gap = (o915 - p_c) / p_c
            if not (0.03 <= abs(gap) <= 0.10):
                continue

            ma200 = float(np.mean(cl_arr[di - 200:di]))
            lo20 = float(np.min(lo_arr[di - 20:di]))
            hi20 = float(np.max(hi_arr[di - 20:di]))
            prev_green = p_c > p_o

            side = -1 if gap > 0 else 1
            c930 = db[max(db.keys())][3]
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
                if p_c > ma200: res["GUp_AboveMA200"].append(rec)
                else: res["GUp_BelowMA200"].append(rec)
                if prev_green: res["GUp_AfterGreenDay"].append(rec)
                else: res["GUp_AfterRedDay"].append(rec)
                if abs(o915 - hi20) / hi20 <= 0.015: res["GUp_At20dHigh_Resist"].append(rec)
            else:
                if p_c > ma200: res["GDn_AboveMA200"].append(rec)
                else: res["GDn_BelowMA200"].append(rec)
                if lo20 > 0 and abs(o915 - lo20) / lo20 <= 0.015: res["GDn_At20dLow_Support"].append(rec)
                if prev_green: res["GDn_AfterGreenDay"].append(rec)
                else: res["GDn_AfterRedDay"].append(rec)

    out = {k: summarize(v) for k, v in res.items()}
    print("\n=== ALL TECHNICAL SHAPES (3%-10%, 09:15 -> 09:30) ===")
    for k in sorted(out.keys()):
        s = out[k]
        print(f"{k:22s} | n={s['n']:4d} | Reversed={s['reversed_pct']:5.1f}% | Continued={s['continued_pct']:5.1f}% | FadePF={s['fade_pf_2sl']:5.2f} Avg={s['fade_avg_pct']:+6.3f}%")
    OUT_PATH.write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
