"""
High-Conviction VWAP Confluence Backtest (995 NSE Stocks, 337 Days)
===================================================================
Tests 3 selective VWAP confluence models (0.06% MIS friction, 60% IS / 40% OOS):
  1. W1_VWAP_Ext5_Rev_30m: Price >= +5% above VWAP + red 5m bar + RVOL>=2x (SHORT, 30m exit, 2% SL)
                           or <= -5% below VWAP + green 5m bar + RVOL>=2x (LONG, 30m exit, 2% SL)
  2. W2_PDH_PDL_VWAP_Ext2: 5m sweep of PDH while >= +2% above VWAP (SHORT, 1.5R)
                           or 5m sweep of PDL while <= -2% below VWAP (LONG, 1.5R)
  3. W3_GDn_BD20L_VWAP_Reclaim: Gap Down -3%..-10% below 20d Low reclaims > VWAP (09:20-10:30, LONG, 1.5R)
"""

import json
import math
from pathlib import Path

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
OHLCV_1M_DIR = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_vwap_confluence.json"
FRICTION_PCT = 0.0006


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n <= 0:
        return (0.0, 0.0)
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return (round(max(0.0, center - half) * 100, 2), round(min(1.0, center + half) * 100, 2))


def summarize(trades):
    n = len(trades)
    if n == 0:
        return {"n": 0}
    arr = np.array(trades, dtype=float)
    wins = int(np.sum(arr > 0))
    gw = float(np.sum(arr[arr > 0]))
    gl = float(np.abs(np.sum(arr[arr < 0])))
    pf = round(gw / gl, 3) if gl > 1e-9 else (99.0 if gw > 0 else 0.0)
    wr = round(wins / n * 100, 2)
    w_lo, w_hi = wilson_ci(wins, n)
    return {"n": n, "wins": wins, "wr_pct": wr, "wr_ci95": [w_lo, w_hi], "pf": pf, "e_r": round(float(arr.mean()), 4)}


def sim_5m(hi, lo, cl, mins, start_idx, end_idx, side, entry, sl, target=None, max_bars=None):
    risk = abs(entry - sl)
    if risk <= 1e-6 or entry <= 0:
        return None
    ex = cl[start_idx]
    limit = end_idx if max_bars is None else min(end_idx, start_idx + max_bars + 1)
    for k in range(start_idx + 1, limit):
        if mins[k] > 915:
            break
        if side == 1:
            if lo[k] <= sl:
                ex = sl; break
            if target is not None and hi[k] >= target:
                ex = target; break
        else:
            if hi[k] >= sl:
                ex = sl; break
            if target is not None and lo[k] <= target:
                ex = target; break
        ex = cl[k]
    raw = (ex - entry) / entry if side == 1 else (entry - ex) / entry
    return ((raw - FRICTION_PCT) * entry) / risk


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

    configs = ["W1_VWAP_Ext5_Rev_30m", "W2_PDH_PDL_VWAP_Ext2_1.5R", "W3_GDn_BD20L_VWAP_Reclaim_1.5R"]
    results = {c: {"is": [], "oos": []} for c in configs}

    for idx_f, (sym, fp) in enumerate(avail_files):
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles", [])
            if len(candles) < 5000:
                continue
        except Exception:
            continue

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
        if nd < 25:
            continue

        d_hi = np.array([np.max(hi[day_starts[k]:day_starts[k + 1]]) for k in range(nd)], dtype=np.float64)
        d_lo = np.array([np.min(lo[day_starts[k]:day_starts[k + 1]]) for k in range(nd)], dtype=np.float64)
        d_cl = np.array([cl[day_starts[k + 1] - 1] for k in range(nd)], dtype=np.float64)

        for di in range(21, nd):
            ds, de = day_starts[di], day_starts[di + 1]
            if de - ds < 20:
                continue
            cur_date = dates[ds]
            bucket = "oos" if cur_date >= split_date else "is"
            prev_c = float(d_cl[di - 1])
            pdh = float(d_hi[di - 1]); pdl = float(d_lo[di - 1])
            lo20 = float(np.min(d_lo[di - 20:di]))

            s_hi = hi[ds:de]; s_lo = lo[ds:de]; s_cl = cl[ds:de]; s_op = op[ds:de]; s_vol = vol[ds:de]; s_mins = mins[ds:de]
            s_len = de - ds
            s_rng = np.maximum(s_hi - s_lo, 1e-6)
            tp = (s_hi + s_lo + s_cl) / 3.0
            cv = np.cumsum(s_vol)
            vwap = np.divide(np.cumsum(tp * s_vol), cv, out=s_cl.copy(), where=cv > 0)
            day_open = float(s_op[0])
            gap = (day_open - prev_c) / prev_c if prev_c > 0 else 0.0

            taken = set()
            for j in range(3, s_len - 3):
                m = int(s_mins[j])
                if m < 560 or m > 885:
                    continue
                c5 = float(s_cl[j]); h5 = float(s_hi[j]); l5 = float(s_lo[j]); o5 = float(s_op[j])
                vw = float(vwap[j])
                if vw <= 0 or c5 <= 0:
                    continue
                dist = (c5 - vw) / vw
                atr15 = float(np.mean(s_rng[max(0, j - 8):j + 1])) * 1.7
                v20 = float(np.mean(s_vol[max(0, j - 20):j]))
                rvol5 = float(s_vol[j]) / max(v20, 1.0)

                # W1: Extreme >= +-5% VWAP stretch + reversal bar + RVOL >= 2x (30m exit, 2% SL)
                if m >= 600 and rvol5 >= 2.0 and "W1_VWAP_Ext5_Rev_30m" not in taken:
                    if dist >= 0.05 and c5 < o5:
                        out = sim_5m(s_hi, s_lo, s_cl, s_mins, j, s_len, -1, c5, c5 * 1.02, max_bars=6)
                        if out is not None: results["W1_VWAP_Ext5_Rev_30m"][bucket].append(out)
                        taken.add("W1_VWAP_Ext5_Rev_30m")
                    elif dist <= -0.05 and c5 > o5:
                        out = sim_5m(s_hi, s_lo, s_cl, s_mins, j, s_len, 1, c5, c5 * 0.98, max_bars=6)
                        if out is not None: results["W1_VWAP_Ext5_Rev_30m"][bucket].append(out)
                        taken.add("W1_VWAP_Ext5_Rev_30m")

                # W2: PDH/PDL Sweep + Extended >= +-2% from VWAP + RVOL >= 1.5x
                if m >= 570 and rvol5 >= 1.5 and "W2_PDH_PDL_VWAP_Ext2_1.5R" not in taken:
                    if h5 > pdh and c5 < pdh and dist >= 0.02:
                        sl = h5 + 0.5 * atr15
                        rk = abs(c5 - sl)
                        if 1e-6 < rk / c5 <= 0.03:
                            out = sim_5m(s_hi, s_lo, s_cl, s_mins, j, s_len, -1, c5, sl, c5 - 1.5 * rk)
                            if out is not None: results["W2_PDH_PDL_VWAP_Ext2_1.5R"][bucket].append(out)
                            taken.add("W2_PDH_PDL_VWAP_Ext2_1.5R")
                    elif l5 < pdl and c5 > pdl and dist <= -0.02:
                        sl = l5 - 0.5 * atr15
                        rk = abs(c5 - sl)
                        if 1e-6 < rk / c5 <= 0.03:
                            out = sim_5m(s_hi, s_lo, s_cl, s_mins, j, s_len, 1, c5, sl, c5 + 1.5 * rk)
                            if out is not None: results["W2_PDH_PDL_VWAP_Ext2_1.5R"][bucket].append(out)
                            taken.add("W2_PDH_PDL_VWAP_Ext2_1.5R")

                # W3: Gap Down -3%..-10% below 20d Low reclaims > VWAP (09:20-10:30)
                if 560 <= m <= 630 and -0.10 <= gap <= -0.03 and day_open < lo20 and "W3_GDn_BD20L_VWAP_Reclaim_1.5R" not in taken:
                    if c5 > vw and s_cl[j - 1] <= vwap[j - 1]:
                        sl = float(np.min(s_lo[:j + 1])) - 0.3 * atr15
                        rk = abs(c5 - sl)
                        if 1e-6 < rk / c5 <= 0.03:
                            out = sim_5m(s_hi, s_lo, s_cl, s_mins, j, s_len, 1, c5, sl, c5 + 1.5 * rk)
                            if out is not None: results["W3_GDn_BD20L_VWAP_Reclaim_1.5R"][bucket].append(out)
                            taken.add("W3_GDn_BD20L_VWAP_Reclaim_1.5R")

        if (idx_f + 1) % 250 == 0:
            print(f"Processed {idx_f + 1}/{len(avail_files)} stocks...", flush=True)

    summary = {"stocks_tested": len(avail_files), "total_days": len(sorted_dates), "split_date_oos": split_date, "strategies": {}}
    print("\n=== HIGH-CONVICTION VWAP CONFLUENCE (MIS 0.06% Friction) ===")
    for cname in configs:
        s_is = summarize(results[cname]["is"])
        s_oos = summarize(results[cname]["oos"])
        summary["strategies"][cname] = {"in_sample": s_is, "out_of_sample": s_oos}
        print(
            f"{cname:32s} | IS: n={s_is.get('n',0):4d} WR={s_is.get('wr_pct',0):5.1f}% PF={s_is.get('pf',0):5.2f} E(R)={s_is.get('e_r',0):+6.3f} "
            f"| OOS: n={s_oos.get('n',0):4d} WR={s_oos.get('wr_pct',0):5.1f}% PF={s_oos.get('pf',0):5.2f} E(R)={s_oos.get('e_r',0):+6.3f}"
        )

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
