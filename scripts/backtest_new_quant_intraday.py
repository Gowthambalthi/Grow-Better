"""
New Institutional Quantitative Alphas Backtest (995 NSE Stocks, 337 Days)
=========================================================================
Tests 4 completely new academic/institutional alphas (60% IS / 40% OOS):
  1. A1_10AM_CrossSect_Overreaction: At 10:00, Top 5 worst drops (-3%..-9% from 09:15 open)
     and Top 5 biggest spikes (+3%..+9%), fade with 2.5% SL to 15:15 EOD (0.06% MIS cost)
  2. A2_Gao2018_AllDay_Mom: 09:15-09:45 >= +1.5% AND 09:45-13:30 >= +0.5% & near HOD (<0.5%),
     enter at 13:30 with 2.0% SL, hold to 15:15 EOD (0.06% MIS cost)
  3. A3_DePrado_5xVol_Ignition: 10:00-13:30, 1h range <= 0.8% + 5m RVOL >= 5.0x + |CLV| >= 0.60,
     SL = 1.5*ATR15, Target = 2.0R (0.06% MIS cost)
  4. A4_LouPolk2019_BTST_Overnight: Buy at 15:15 stocks down -2.5%..-7% intraday above MA200,
     sell next day at 09:15 open (0.28% delivery cost AND 0.06% zero-STT/intraday comparison)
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
OUT_PATH = ROOT / "data" / "backtest_new_quant_alphas.json"
MIS_COST = 0.0006
DEL_COST = 0.0028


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

    a1_by_date = defaultdict(list)
    a4_by_date = defaultdict(list)
    res = defaultdict(lambda: {"is": [], "oos": []})

    for idx_f, (sym, fp) in enumerate(avail_files):
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles", [])
            if len(candles) < 5000:
                continue
        except Exception:
            continue

        # Aggregate 1m -> 5m bars
        dates, b_mins, b_op, b_hi, b_lo, b_cl, b_vol = [], [], [], [], [], [], []
        cur_key = None
        for c in candles:
            ts = c[0]; d_str = ts[:10]
            m = int(ts[11:13]) * 60 + int(ts[14:16])
            if m < 555 or m > 915:
                continue
            bm = m - (m % 5)
            key = (d_str, bm)
            if key != cur_key:
                if cur_key is not None:
                    dates.append(cur_key[0]); b_mins.append(cur_key[1])
                    b_op.append(co); b_hi.append(ch); b_lo.append(cl_); b_cl.append(cc); b_vol.append(cv)
                cur_key = key
                co, ch, cl_, cc, cv = float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5])
            else:
                if c[2] > ch: ch = float(c[2])
                if c[3] < cl_: cl_ = float(c[3])
                cc = float(c[4]); cv += float(c[5])
        if cur_key is not None:
            dates.append(cur_key[0]); b_mins.append(cur_key[1])
            b_op.append(co); b_hi.append(ch); b_lo.append(cl_); b_cl.append(cc); b_vol.append(cv)

        n5 = len(dates)
        if n5 < 500:
            continue
        mins = np.array(b_mins, dtype=np.int32)
        op = np.array(b_op, dtype=np.float64); hi = np.array(b_hi, dtype=np.float64)
        lo = np.array(b_lo, dtype=np.float64); cl = np.array(b_cl, dtype=np.float64); vol = np.array(b_vol, dtype=np.float64)

        day_starts = [0]
        for i in range(1, n5):
            if dates[i] != dates[i - 1]:
                day_starts.append(i)
        day_starts.append(n5)
        nd = len(day_starts) - 1
        if nd < 205:
            continue

        d_cl = np.array([cl[day_starts[k + 1] - 1] for k in range(nd)], dtype=np.float64)
        d_op = np.array([op[day_starts[k]] for k in range(nd)], dtype=np.float64)

        for di in range(200, nd - 1):
            ds, de = day_starts[di], day_starts[di + 1]
            if de - ds < 40:
                continue
            cur_date = dates[ds]
            bucket = "oos" if cur_date >= split_date else "is"
            ma200 = float(np.mean(d_cl[di - 200:di]))

            s_hi = hi[ds:de]; s_lo = lo[ds:de]; s_cl = cl[ds:de]; s_op = op[ds:de]; s_vol = vol[ds:de]; s_mins = mins[ds:de]
            s_len = de - ds
            s_rng = np.maximum(s_hi - s_lo, 1e-6)
            o915 = float(s_op[0]); ceod = float(s_cl[-1])
            next_o = float(d_op[di + 1])

            # A1: 10:00 Cross-Sectional Overreaction
            idx10 = int(np.searchsorted(s_mins, 600))
            if 2 < idx10 < s_len - 5 and o915 > 0:
                c10 = float(s_cl[idx10])
                mv10 = (c10 - o915) / o915
                if 0.03 <= abs(mv10) <= 0.09:
                    side = -1 if mv10 > 0 else 1
                    sl = c10 * (1.025 if side == -1 else 0.975)
                    ex = ceod
                    for k in range(idx10 + 1, s_len):
                        if (side == -1 and s_hi[k] >= sl) or (side == 1 and s_lo[k] <= sl):
                            ex = sl; break
                    ret_10 = ((c10 - ex) / c10 if side == -1 else (ex - c10) / c10) - MIS_COST
                    a1_by_date[cur_date].append({"abs_mv": abs(mv10), "side": side, "ret": ret_10})

            # A4: Lou-Polk BTST Overnight (15:15 buy stocks down -2.5%..-7% intraday above MA200 -> next 09:15 open)
            if o915 > 0 and ceod > ma200 and next_o > 0:
                intra_ret = (ceod - o915) / o915
                if -0.07 <= intra_ret <= -0.025:
                    ov_ret_del = (next_o - ceod) / ceod - DEL_COST
                    a4_by_date[cur_date].append({"drop": intra_ret, "ret_del": ov_ret_del})

            # A2: Gao et al. (2018) All-Day Institutional Momentum (13:30 -> 15:15)
            idx945 = int(np.searchsorted(s_mins, 585))
            idx1330 = int(np.searchsorted(s_mins, 810))
            if 2 < idx945 < idx1330 < s_len - 3 and o915 > 0:
                c945 = float(s_cl[idx945]); c1330 = float(s_cl[idx1330])
                hod = float(np.max(s_hi[:idx1330 + 1]))
                r1 = (c945 - o915) / o915
                r2 = (c1330 - c945) / c945
                if r1 >= 0.015 and r2 >= 0.005 and c1330 >= hod * 0.995:
                    sl = c1330 * 0.98
                    ex = ceod
                    for k in range(idx1330 + 1, s_len):
                        if s_lo[k] <= sl:
                            ex = sl; break
                    res["A2_Gao2018_AllDay_Mom"][bucket].append((ex - c1330) / c1330 - MIS_COST)

            # A3: De Prado 5x Volume Ignition out of 1h Tight Range (10:00-13:30)
            taken_a3 = False
            for j in range(12, s_len - 5):
                m = int(s_mins[j])
                if m < 600 or m > 810 or taken_a3:
                    continue
                v20 = float(np.mean(s_vol[max(0, j - 20):j]))
                if v20 <= 0 or s_vol[j] / v20 < 5.0:
                    continue
                box_hi = float(np.max(s_hi[j - 12:j])); box_lo = float(np.min(s_lo[j - 12:j]))
                if box_lo <= 0 or (box_hi - box_lo) / box_lo > 0.008:
                    continue
                c5 = float(s_cl[j]); h5 = float(s_hi[j]); l5 = float(s_lo[j])
                clv = (2.0 * c5 - h5 - l5) / max(h5 - l5, 1e-6)
                atr15 = float(np.mean(s_rng[j - 8:j + 1])) * 1.7
                if c5 > box_hi and clv >= 0.60:
                    sl = c5 - 1.5 * atr15; rk = c5 - sl
                    if 1e-6 < rk / c5 <= 0.03:
                        tgt = c5 + 2.0 * rk; ex = ceod
                        for k in range(j + 1, s_len):
                            if s_lo[k] <= sl: ex = sl; break
                            if s_hi[k] >= tgt: ex = tgt; break
                        res["A3_DePrado_5xVol_Ignition"][bucket].append((ex - c5) / c5 - MIS_COST)
                        taken_a3 = True

        if (idx_f + 1) % 250 == 0:
            print(f"Processed {idx_f + 1}/{len(avail_files)} stocks...", flush=True)

    # Top 5 per day for A1 and A4
    for dt, items in a1_by_date.items():
        bucket = "oos" if dt >= split_date else "is"
        for it in sorted(items, key=lambda x: -x["abs_mv"])[:5]:
            res["A1_10AM_Top5_Overreaction"][bucket].append(it["ret"])
            if it["side"] == 1:
                res["A1_10AM_DipBuy_Only"][bucket].append(it["ret"])

    for dt, items in a4_by_date.items():
        bucket = "oos" if dt >= split_date else "is"
        for it in sorted(items, key=lambda x: x["drop"])[:5]:
            res["A4_LouPolk_BTST_Del028"][bucket].append(it["ret_del"])

    summary = {"stocks_tested": len(avail_files), "total_days": len(sorted_dates), "split_date_oos": split_date, "strategies": {}}
    print("\n=== NEW INSTITUTIONAL QUANT ALPHAS ===")
    for k in sorted(res.keys()):
        s_is = summarize(res[k]["is"])
        s_oos = summarize(res[k]["oos"])
        summary["strategies"][k] = {"in_sample": s_is, "out_of_sample": s_oos}
        print(
            f"{k:28s} | IS: n={s_is.get('n',0):4d} WR={s_is.get('wr_pct',0):5.1f}% PF={s_is.get('pf',0):5.2f} Avg={s_is.get('avg_ret_pct',0):+6.3f}% "
            f"| OOS: n={s_oos.get('n',0):4d} WR={s_oos.get('wr_pct',0):5.1f}% PF={s_oos.get('pf',0):5.2f} Avg={s_oos.get('avg_ret_pct',0):+6.3f}%"
        )

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
