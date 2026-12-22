"""
09:14 Pre-Open Confirmation Backtest (Strictly 09:15 -> 09:30 Exit, 2% SL)
==========================================================================
Across 995 liquid NSE stocks (337 days, 2025-05-28 to 2026-10-05, OOS >= 2026-03-18).
Tests 09:14 pre-market confirmations on Top-10 widest gaps (2% <= |gap| <= 10%):
  1. Base_Gap2to10_930: All Top-10 gaps 2%-10% reversed, exit 09:30
  2. C1_2DayExhaustion: Gap Up after prev day >= +1%, Gap Down after prev day <= -1%
  3. C2_CounterMA20: Gap Up when prev_close < MA20, Gap Down when prev_close > MA20
  4. C3_RSI2_Extreme: Gap Up when prev RSI(2) > 80, Gap Down when prev RSI(2) < 20
  5. C4_2Day_OR_RSI2: Either C1 or C3
"""

import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
OHLCV_1M_DIR = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_pre40_0914_confirm.json"
FRICTION_PCT = 0.0006


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n <= 0:
        return (0.0, 0.0)
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return (round(max(0.0, center - half) * 100, 2), round(min(1.0, center + half) * 100, 2))


def summarize(rets):
    n = len(rets)
    if n == 0:
        return {"n": 0}
    arr = np.array(rets, dtype=float)
    wins = int(np.sum(arr > 0))
    gw = float(np.sum(arr[arr > 0]))
    gl = float(np.abs(np.sum(arr[arr < 0])))
    pf = round(gw / gl, 3) if gl > 1e-9 else (99.0 if gw > 0 else 0.0)
    wr = round(wins / n * 100, 2)
    w_lo, w_hi = wilson_ci(wins, n)
    return {"n": n, "wins": wins, "wr_pct": wr, "wr_ci95": [w_lo, w_hi], "pf": pf, "avg_ret_pct": round(float(arr.mean()) * 100, 3)}


def main():
    uni = orjson.loads(UNIVERSE_PATH.read_bytes())
    symbols = [s["symbol"] if isinstance(s, dict) else str(s) for s in uni["stocks"]]
    avail_files = [(sym, OHLCV_1M_DIR / f"{sym}.json") for sym in symbols if (OHLCV_1M_DIR / f"{sym}.json").exists()]
    print(f"Available files: {len(avail_files)}", flush=True)

    sample_dates = set()
    for _, fp in avail_files[:5]:
        d = orjson.loads(fp.read_bytes())
        for row in d.get("candles", []):
            sample_dates.add(row[0][:10])
    sorted_dates = sorted(sample_dates)
    split_date = sorted_dates[int(len(sorted_dates) * 0.60)]
    print(f"Dates: {sorted_dates[0]} to {sorted_dates[-1]} ({len(sorted_dates)} days) | OOS >= {split_date}", flush=True)

    by_date = defaultdict(list)

    for idx_f, (sym, fp) in enumerate(avail_files):
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles", [])
            if len(candles) < 5000:
                continue
        except Exception:
            continue

        # Build daily closes + 09:15-09:30 bars
        days_data = []  # (dt, close, bars_915_930)
        cur_date = None
        bars = {}
        last_c = 0.0
        for c in candles:
            ts = c[0]
            dt = ts[:10]
            if dt != cur_date:
                if cur_date is not None:
                    days_data.append((cur_date, last_c, bars))
                cur_date = dt
                bars = {}
            m = int(ts[11:13]) * 60 + int(ts[14:16])
            if 555 <= m <= 569:
                bars[m] = (float(c[1]), float(c[2]), float(c[3]), float(c[4]))
            last_c = float(c[4])
        if cur_date is not None:
            days_data.append((cur_date, last_c, bars))

        if len(days_data) < 25:
            continue

        closes = np.array([x[1] for x in days_data], dtype=np.float64)
        # Daily MA20 & RSI(2)
        for di in range(21, len(days_data)):
            dt, _, db = days_data[di]
            if 555 not in db:
                continue
            p_c = float(closes[di - 1])
            pp_c = float(closes[di - 2])
            if p_c <= 0 or pp_c <= 0:
                continue
            o915 = db[555][0]
            gap = (o915 - p_c) / p_c
            if not (0.02 <= abs(gap) <= 0.10):
                continue

            ma20 = float(np.mean(closes[di - 20:di]))
            prev_ret = (p_c - pp_c) / pp_c

            # Simple 2-day RSI proxy on closes[di-3:di]
            diffs = np.diff(closes[di - 4:di])
            g = float(np.sum(diffs[diffs > 0]))
            l = float(np.abs(np.sum(diffs[diffs < 0])))
            rsi3 = 100.0 if l <= 1e-9 else (100.0 - 100.0 / (1.0 + g / l))

            # Sim 09:15 -> 09:30 reversed with 2% SL
            side = -1 if gap > 0 else 1
            sl = o915 * (1.02 if side == -1 else 0.98)
            ex = o915
            for m in range(555, 570):
                if m not in db:
                    continue
                _, h, l_, c_ = db[m]
                if side == -1 and h >= sl:
                    ex = sl
                    break
                if side == 1 and l_ <= sl:
                    ex = sl
                    break
                ex = c_
            ret = ((o915 - ex) / o915 if side == -1 else (ex - o915) / o915) - FRICTION_PCT

            c1 = (gap > 0 and prev_ret >= 0.01) or (gap < 0 and prev_ret <= -0.01)
            c2 = (gap > 0 and p_c < ma20) or (gap < 0 and p_c > ma20)
            c3 = (gap > 0 and rsi3 >= 80.0) or (gap < 0 and rsi3 <= 20.0)
            by_date[dt].append({"abs_gap": abs(gap), "ret": ret, "c1": c1, "c2": c2, "c3": c3})

        if (idx_f + 1) % 250 == 0:
            print(f"Processed {idx_f + 1}/{len(avail_files)} stocks...", flush=True)

    res = defaultdict(lambda: {"is": [], "oos": []})
    for dt, items in by_date.items():
        bucket = "oos" if dt >= split_date else "is"
        top10 = sorted(items, key=lambda x: -x["abs_gap"])[:10]
        for it in top10:
            res["Base_Gap2to10_930"][bucket].append(it["ret"])
            if it["c1"]:
                res["C1_2DayExhaustion"][bucket].append(it["ret"])
            if it["c2"]:
                res["C2_CounterMA20"][bucket].append(it["ret"])
            if it["c3"]:
                res["C3_RSI3_Extreme"][bucket].append(it["ret"])
            if it["c1"] or it["c3"]:
                res["C4_2Day_OR_RSI3"][bucket].append(it["ret"])

    summary = {"stocks_tested": len(avail_files), "total_days": len(sorted_dates), "split_date_oos": split_date, "strategies": {}}
    print("\n=== 09:14 PRE-OPEN CONFIRMATION BACKTEST (09:15->09:30, 0.06% Friction) ===")
    for k in sorted(res.keys()):
        s_is = summarize(res[k]["is"])
        s_oos = summarize(res[k]["oos"])
        summary["strategies"][k] = {"in_sample": s_is, "out_of_sample": s_oos}
        print(
            f"{k:22s} | IS: n={s_is.get('n',0):4d} WR={s_is.get('wr_pct',0):5.1f}% PF={s_is.get('pf',0):5.2f} Avg={s_is.get('avg_ret_pct',0):+6.3f}% "
            f"| OOS: n={s_oos.get('n',0):4d} WR={s_oos.get('wr_pct',0):5.1f}% PF={s_oos.get('pf',0):5.2f} Avg={s_oos.get('avg_ret_pct',0):+6.3f}%"
        )

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
