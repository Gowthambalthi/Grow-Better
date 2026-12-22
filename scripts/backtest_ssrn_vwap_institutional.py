"""
SSRN & Google Scholar Institutional VWAP Strategies Backtest (995 NSE Stocks, 337 Days)
======================================================================================
Tests 5 institutional VWAP frameworks (0.06% MIS friction, 60% IS / 40% OOS):
  1. V1_Zarattini_ORB15_VWAP_EOD: After 09:30, first 5m break of ORB15 High while Close > VWAP
     (or ORB15 Low while Close < VWAP) + RVOL >= 2.0x, SL = VWAP (or 1.0*ATR15), hold to 15:15 EOD
  2. V2_Zarattini_VWAP_Cross_5m: 5m bar crosses above/below VWAP (with RVOL >= 1.5x),
     exit on opposite VWAP cross or 15:15 EOD (tested on liquid stocks)
  3. V3_VWAP_2Sigma_MeanRev: After 10:00, Z-score from VWAP >= +2.0 (SHORT to VWAP)
     or <= -2.0 (LONG to VWAP), SL = 1.0*ATR15
  4. V4_Gap_VWAP_Cross_0920: Overnight |Gap| >= 2.0% crosses VWAP (GapUp drops < VWAP -> SHORT;
     GapDn reclaims > VWAP -> LONG) in 09:20-10:30, SL = 1.0*ATR15, Target = 2.0R or 15:15 EOD
  5. V5_Morning_VWAP_Trail_15R: Trend pullback to VWAP (10:00-13:00, morning move >= +1.5%),
     bounce > VWAP with RVOL >= 1.5x, SL = VWAP - 1.0*ATR15, hold to 15:15 EOD (no cap)
"""

import json
import math
from pathlib import Path

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
OHLCV_1M_DIR = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_ssrn_vwap.json"
FRICTION_PCT = 0.0006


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
    arr = np.array(trades, dtype=float)
    wins = int(np.sum(arr > 0))
    gw = float(np.sum(arr[arr > 0]))
    gl = float(np.abs(np.sum(arr[arr < 0])))
    pf = round(gw / gl, 3) if gl > 1e-9 else (99.0 if gw > 0 else 0.0)
    wr = round(wins / n * 100, 2)
    w_lo, w_hi = wilson_ci(wins, n)
    er, er_lo, er_hi = mean_ci(arr)
    return {"n": n, "wins": wins, "wr_pct": wr, "wr_ci95": [w_lo, w_hi], "pf": pf, "e_r": er, "e_r_ci95": [er_lo, er_hi]}


def sim_5m(hi, lo, cl, mins, vwap, start_idx, end_idx, side, entry, sl, target=None, exit_on_vwap_cross=False):
    risk = abs(entry - sl)
    if risk <= 1e-6 or entry <= 0:
        return None
    ex = cl[start_idx]
    for k in range(start_idx + 1, end_idx):
        if mins[k] > 915:
            break
        if side == 1:
            if lo[k] <= sl:
                ex = sl; break
            if target is not None and hi[k] >= target:
                ex = target; break
            if exit_on_vwap_cross and cl[k] < vwap[k]:
                ex = cl[k]; break
        else:
            if hi[k] >= sl:
                ex = sl; break
            if target is not None and lo[k] <= target:
                ex = target; break
            if exit_on_vwap_cross and cl[k] > vwap[k]:
                ex = cl[k]; break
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

    configs = [
        "V1_Zarattini_ORB15_VWAP_EOD",
        "V1_Zarattini_ORB15_VWAP_2R",
        "V2_Zarattini_VWAP_Cross_EOD",
        "V3_VWAP_2Sigma_MeanRev",
        "V4_Gap_VWAP_Cross_2R",
        "V4_Gap_VWAP_Cross_EOD",
        "V5_Morning_VWAP_Bounce_EOD",
    ]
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
            if m < 555 or m > 925:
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
        op = np.array(b_op, dtype=np.float64)
        hi = np.array(b_hi, dtype=np.float64)
        lo = np.array(b_lo, dtype=np.float64)
        cl = np.array(b_cl, dtype=np.float64)
        vol = np.array(b_vol, dtype=np.float64)

        day_starts = [0]
        for i in range(1, n5):
            if dates[i] != dates[i - 1]:
                day_starts.append(i)
        day_starts.append(n5)

        for di in range(1, len(day_starts) - 1):
            ps, pe = day_starts[di - 1], day_starts[di]
            ds, de = day_starts[di], day_starts[di + 1]
            if pe - ps < 15 or de - ds < 20:
                continue
            cur_date = dates[ds]
            bucket = "oos" if cur_date >= split_date else "is"
            prev_c = float(cl[pe - 1])

            s_hi = hi[ds:de]; s_lo = lo[ds:de]; s_cl = cl[ds:de]; s_op = op[ds:de]; s_vol = vol[ds:de]; s_mins = mins[ds:de]
            s_len = de - ds
            s_rng = np.maximum(s_hi - s_lo, 1e-6)

            tp = (s_hi + s_lo + s_cl) / 3.0
            cv = np.cumsum(s_vol)
            vwap = np.divide(np.cumsum(tp * s_vol), cv, out=s_cl.copy(), where=cv > 0)
            # Rolling VWAP std dev
            tp2_v = np.cumsum((tp ** 2) * s_vol)
            var = np.maximum(np.divide(tp2_v, cv, out=np.zeros_like(tp), where=cv > 0) - vwap ** 2, 1e-8)
            vw_std = np.sqrt(var)

            orb_mask = (s_mins >= 555) & (s_mins < 570)
            if not np.any(orb_mask):
                continue
            orb_h = float(np.max(s_hi[orb_mask]))
            orb_l = float(np.min(s_lo[orb_mask]))
            day_open = float(s_op[0])
            gap = (day_open - prev_c) / prev_c if prev_c > 0 else 0.0

            morn_idx = np.searchsorted(s_mins, 600)
            morn_ret = (float(s_cl[morn_idx - 1]) - day_open) / day_open if morn_idx > 2 and day_open > 0 else 0.0

            taken = set()
            for j in range(3, s_len - 3):
                m = int(s_mins[j])
                if m < 570 or m > 885:
                    continue
                c5 = float(s_cl[j]); h5 = float(s_hi[j]); l5 = float(s_lo[j]); o5 = float(s_op[j])
                vw = float(vwap[j]); sd = float(vw_std[j])
                atr15 = float(np.mean(s_rng[max(0, j - 8):j + 1])) * 1.7
                v20 = float(np.mean(s_vol[max(0, j - 20):j])) if j > 0 else 1.0
                rvol5 = float(s_vol[j]) / max(v20, 1.0)

                # V1: Zarattini ORB15 + VWAP + RVOL >= 2.0x
                if "V1_Zarattini_ORB15_VWAP_EOD" not in taken and rvol5 >= 2.0:
                    side = 1 if (c5 > orb_h and c5 > vw) else (-1 if (c5 < orb_l and c5 < vw) else 0)
                    if side != 0:
                        sl = (min(vw, orb_l) if side == 1 else max(vw, orb_h))
                        if abs(c5 - sl) < 0.3 * atr15:
                            sl = c5 - side * 1.0 * atr15
                        rk = abs(c5 - sl)
                        if 1e-6 < rk / c5 <= 0.03:
                            o_eod = sim_5m(s_hi, s_lo, s_cl, s_mins, vwap, j, s_len, side, c5, sl, None, exit_on_vwap_cross=True)
                            o_2r = sim_5m(s_hi, s_lo, s_cl, s_mins, vwap, j, s_len, side, c5, sl, c5 + side * 2.0 * rk)
                            if o_eod is not None: results["V1_Zarattini_ORB15_VWAP_EOD"][bucket].append(o_eod)
                            if o_2r is not None: results["V1_Zarattini_ORB15_VWAP_2R"][bucket].append(o_2r)
                            taken.add("V1_Zarattini_ORB15_VWAP_EOD")

                # V2: Zarattini Pure VWAP Cross (5m bar crosses VWAP with RVOL >= 1.5x)
                if "V2_Zarattini_VWAP_Cross_EOD" not in taken and rvol5 >= 1.5 and j >= 4:
                    side = 1 if (s_cl[j - 1] <= vwap[j - 1] and c5 > vw) else (-1 if (s_cl[j - 1] >= vwap[j - 1] and c5 < vw) else 0)
                    if side != 0:
                        sl = c5 - side * 1.0 * atr15
                        if 1e-6 < abs(c5 - sl) / c5 <= 0.03:
                            o_c = sim_5m(s_hi, s_lo, s_cl, s_mins, vwap, j, s_len, side, c5, sl, None, exit_on_vwap_cross=True)
                            if o_c is not None: results["V2_Zarattini_VWAP_Cross_EOD"][bucket].append(o_c)
                            taken.add("V2_Zarattini_VWAP_Cross_EOD")

                # V3: Institutional 2-Sigma VWAP Mean Reversion (after 10:00)
                if m >= 600 and "V3_VWAP_2Sigma_MeanRev" not in taken and sd > 1e-6:
                    z = (c5 - vw) / sd
                    if z >= 2.0 and c5 < o5:
                        sl = h5 + 1.0 * atr15
                        if 1e-6 < (sl - c5) / c5 <= 0.03:
                            o_mr = sim_5m(s_hi, s_lo, s_cl, s_mins, vwap, j, s_len, -1, c5, sl, vw)
                            if o_mr is not None: results["V3_VWAP_2Sigma_MeanRev"][bucket].append(o_mr)
                            taken.add("V3_VWAP_2Sigma_MeanRev")
                    elif z <= -2.0 and c5 > o5:
                        sl = l5 - 1.0 * atr15
                        if 1e-6 < (c5 - sl) / c5 <= 0.03:
                            o_mr = sim_5m(s_hi, s_lo, s_cl, s_mins, vwap, j, s_len, 1, c5, sl, vw)
                            if o_mr is not None: results["V3_VWAP_2Sigma_MeanRev"][bucket].append(o_mr)
                            taken.add("V3_VWAP_2Sigma_MeanRev")

                # V4: Gap + VWAP Cross (09:20-10:30, |gap| >= 2%)
                if 560 <= m <= 630 and abs(gap) >= 0.02 and "V4_Gap_VWAP_Cross_EOD" not in taken:
                    side = -1 if (gap >= 0.02 and c5 < vw and s_cl[j - 1] >= vwap[j - 1]) else (1 if (gap <= -0.02 and c5 > vw and s_cl[j - 1] <= vwap[j - 1]) else 0)
                    if side != 0:
                        sl = c5 - side * 1.0 * atr15
                        rk = abs(c5 - sl)
                        if 1e-6 < rk / c5 <= 0.03:
                            o_g2 = sim_5m(s_hi, s_lo, s_cl, s_mins, vwap, j, s_len, side, c5, sl, c5 + side * 2.0 * rk)
                            o_ge = sim_5m(s_hi, s_lo, s_cl, s_mins, vwap, j, s_len, side, c5, sl, None, exit_on_vwap_cross=True)
                            if o_g2 is not None: results["V4_Gap_VWAP_Cross_2R"][bucket].append(o_g2)
                            if o_ge is not None: results["V4_Gap_VWAP_Cross_EOD"][bucket].append(o_ge)
                            taken.add("V4_Gap_VWAP_Cross_EOD")

                # V5: Morning Strong Trend + VWAP Pullback Bounce (10:00-13:00, hold to VWAP cross/EOD)
                if 600 <= m <= 780 and "V5_Morning_VWAP_Bounce_EOD" not in taken and rvol5 >= 1.5:
                    if morn_ret >= 0.015 and l5 <= vw * 1.001 and c5 > vw and c5 > o5:
                        sl = min(l5, vw) - 1.0 * atr15
                        if 1e-6 < (c5 - sl) / c5 <= 0.03:
                            o_v5 = sim_5m(s_hi, s_lo, s_cl, s_mins, vwap, j, s_len, 1, c5, sl, None, exit_on_vwap_cross=True)
                            if o_v5 is not None: results["V5_Morning_VWAP_Bounce_EOD"][bucket].append(o_v5)
                            taken.add("V5_Morning_VWAP_Bounce_EOD")

        if (idx_f + 1) % 250 == 0:
            print(f"Processed {idx_f + 1}/{len(avail_files)} stocks...", flush=True)

    summary = {"stocks_tested": len(avail_files), "total_days": len(sorted_dates), "split_date_oos": split_date, "strategies": {}}
    print("\n=== SSRN INSTITUTIONAL VWAP STRATEGIES BACKTEST (MIS 0.06% Friction) ===")
    for cname in configs:
        s_is = summarize(results[cname]["is"])
        s_oos = summarize(results[cname]["oos"])
        summary["strategies"][cname] = {"in_sample": s_is, "out_of_sample": s_oos}
        print(
            f"{cname:30s} | IS: n={s_is.get('n',0):5d} WR={s_is.get('wr_pct',0):5.1f}% PF={s_is.get('pf',0):5.2f} E(R)={s_is.get('e_r',0):+6.3f} "
            f"| OOS: n={s_oos.get('n',0):5d} WR={s_oos.get('wr_pct',0):5.1f}% PF={s_oos.get('pf',0):5.2f} E(R)={s_oos.get('e_r',0):+6.3f}"
        )

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
