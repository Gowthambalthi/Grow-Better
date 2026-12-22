"""
Pre-Open 40 Gap % Band & Stop-Loss Optimization (09:15 -> 09:30 Exit)
======================================================================
Across 995 liquid NSE stocks (337 days, 2025-05-28 to 2026-10-05, OOS >= 2026-03-18).
Tests which Gap % band (2-3.5%, 3.5-5%, 5-7%, 7-10%, 3-8%, 2-6%)
and Stop-Loss (1.5%, 2.0%, 3.0%, No SL) gives the highest Win Rate, Avg Win %, and PF.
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
OUT_PATH = ROOT / "data" / "backtest_pre40_bands_sl.json"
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
    avg_win = round(float(arr[arr > 0].mean()) * 100, 2) if wins > 0 else 0.0
    return {
        "n": n,
        "wins": wins,
        "wr_pct": wr,
        "wr_ci95": [w_lo, w_hi],
        "pf": pf,
        "avg_ret_pct": round(float(arr.mean()) * 100, 3),
        "avg_win_pct": avg_win,
    }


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

        days_data = []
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
        for di in range(21, len(days_data)):
            dt, _, db = days_data[di]
            if 555 not in db:
                continue
            p_c = float(closes[di - 1])
            if p_c <= 0:
                continue
            o915 = db[555][0]
            gap = (o915 - p_c) / p_c
            if not (0.02 <= abs(gap) <= 0.10):
                continue

            ma20 = float(np.mean(closes[di - 20:di]))
            c_ma20 = (gap > 0 and p_c < ma20) or (gap < 0 and p_c > ma20)
            side = -1 if gap > 0 else 1

            def sim_sl(sl_pct):
                sl = o915 * (1.0 + sl_pct if side == -1 else 1.0 - sl_pct) if sl_pct is not None else None
                ex = o915
                for m in range(555, 570):
                    if m not in db:
                        continue
                    _, h, l_, c_ = db[m]
                    if sl is not None:
                        if side == -1 and h >= sl:
                            ex = sl
                            break
                        if side == 1 and l_ <= sl:
                            ex = sl
                            break
                    ex = c_
                return ((o915 - ex) / o915 if side == -1 else (ex - o915) / o915) - FRICTION_PCT

            by_date[dt].append({
                "abs_gap": abs(gap),
                "c_ma20": c_ma20,
                "r15": sim_sl(0.015),
                "r20": sim_sl(0.020),
                "r30": sim_sl(0.030),
                "r_no": sim_sl(None),
            })

        if (idx_f + 1) % 250 == 0:
            print(f"Processed {idx_f + 1}/{len(avail_files)} stocks...", flush=True)

    res = defaultdict(lambda: {"is": [], "oos": []})
    for dt, items in by_date.items():
        bucket = "oos" if dt >= split_date else "is"
        top10 = sorted(items, key=lambda x: -x["abs_gap"])[:10]
        for it in top10:
            ag = it["abs_gap"]
            # SL tests (All & Counter-MA20)
            for sl_k in ("r15", "r20", "r30", "r_no"):
                res[f"All_{sl_k}"][bucket].append(it[sl_k])
                if it["c_ma20"]:
                    res[f"CMA20_{sl_k}"][bucket].append(it[sl_k])

            # Gap % bands (at 2% SL and 3% SL, Counter-MA20)
            if it["c_ma20"]:
                if 0.02 <= ag < 0.035:
                    res["Band_2.0_3.5_r20"][bucket].append(it["r20"])
                elif 0.035 <= ag < 0.05:
                    res["Band_3.5_5.0_r20"][bucket].append(it["r20"])
                elif 0.05 <= ag < 0.07:
                    res["Band_5.0_7.0_r20"][bucket].append(it["r20"])
                else:
                    res["Band_7.0_10.0_r20"][bucket].append(it["r20"])

                if 0.02 <= ag <= 0.06:
                    res["Band_2.0_6.0_r20"][bucket].append(it["r20"])
                    res["Band_2.0_6.0_r30"][bucket].append(it["r30"])
                if 0.03 <= ag <= 0.08:
                    res["Band_3.0_8.0_r20"][bucket].append(it["r20"])
                    res["Band_3.0_8.0_r30"][bucket].append(it["r30"])

    summary = {"stocks_tested": len(avail_files), "total_days": len(sorted_dates), "split_date_oos": split_date, "strategies": {}}
    print("\n=== PRE-OPEN 40 GAP BANDS & SL (09:15->09:30, 0.06% Friction) ===")
    for k in sorted(res.keys()):
        s_is = summarize(res[k]["is"])
        s_oos = summarize(res[k]["oos"])
        summary["strategies"][k] = {"in_sample": s_is, "out_of_sample": s_oos}
        print(
            f"{k:22s} | IS: n={s_is.get('n',0):4d} WR={s_is.get('wr_pct',0):5.1f}% PF={s_is.get('pf',0):5.2f} Avg={s_is.get('avg_ret_pct',0):+6.3f}% "
            f"| OOS: n={s_oos.get('n',0):4d} WR={s_oos.get('wr_pct',0):5.1f}% PF={s_oos.get('pf',0):5.2f} Avg={s_oos.get('avg_ret_pct',0):+6.3f}% AvgWin={s_oos.get('avg_win_pct',0):5.2f}%"
        )

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
