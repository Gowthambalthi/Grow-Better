"""
Intraday Scope Discovery Backtest (995 Liquid NSE Stocks, 337 Days)
===================================================================
Tests whether wider-stop / structural intraday edges achieve OOS PF > 1.05 & WR >= 50%:
1. E1_GapFade_5m: Overnight Gap >= +1.5%..+5.0% (SHORT on 5m low break at 09:20-09:45)
                  or <= -1.5%..-5.0% (LONG on 5m high break), SL = day extreme + 0.3*ATR15, 1.0R & 1.5R
2. E2_VWAP_TrendPullback: Strong morning trend (09:15-10:00 >= +1.0% & above VWAP),
                          pullback touches VWAP (10:00-13:30) and bounces with green 5m bar, SL = 1.0*ATR15
3. E3_TightSqueeze_BO: 30m (6x5m) range <= 0.40% near HOD/LOD (10:00-14:00),
                       breaks out with 5m RVOL >= 2.0x, SL = opposite range + 0.2*ATR15
4. E4_PDH_PDL_WideStop_Sweep: 15m PDH/PDL sweep with wider 1.0*ATR15 SL (escaping 1m/5m noise)
                              + Daily EMA20 alignment (only SHORT PDH if < EMA20, LONG PDL if > EMA20)

Deducts 0.06% Zerodha MIS round-trip friction.
Splits dates 60% In-Sample / 40% Out-of-Sample.
"""

import json
import math
from pathlib import Path

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
OHLCV_1M_DIR = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_intraday_scope.json"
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
    r_vals = [t[0] for t in trades]
    wins = sum(1 for r in r_vals if r > 0)
    gw = sum(r for r in r_vals if r > 0)
    gl = abs(sum(r for r in r_vals if r < 0))
    pf = round(gw / gl, 3) if gl > 1e-9 else (99.0 if gw > 0 else 0.0)
    wr = round(wins / n * 100, 2)
    w_lo, w_hi = wilson_ci(wins, n)
    er, er_lo, er_hi = mean_ci(r_vals)
    eod_pct = round(sum(1 for t in trades if t[1] == "EOD_1515") / n * 100, 1)
    return {
        "n": n,
        "wins": wins,
        "wr_pct": wr,
        "wr_ci95": [w_lo, w_hi],
        "pf": pf,
        "e_r": er,
        "e_r_ci95": [er_lo, er_hi],
        "eod_pct": eod_pct,
    }


def simulate_5m_exit(hi, lo, cl, mins, start_idx, end_idx, side, entry, sl, target):
    risk = abs(entry - sl)
    if risk <= 1e-6 or entry <= 0:
        return None
    exit_px = cl[start_idx]
    reason = "EOD_1515"
    for k in range(start_idx + 1, end_idx):
        if mins[k] > 915:
            break
        if side == 1:
            if lo[k] <= sl:
                exit_px, reason = sl, "SL"
                break
            if hi[k] >= target:
                exit_px, reason = target, "TARGET"
                break
        else:
            if hi[k] >= sl:
                exit_px, reason = sl, "SL"
                break
            if lo[k] <= target:
                exit_px, reason = target, "TARGET"
                break
        exit_px = cl[k]
    raw_ret = (exit_px - entry) / entry if side == 1 else (entry - exit_px) / entry
    net_ret = raw_ret - FRICTION_PCT
    return ((net_ret * entry) / risk, reason)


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
        "E1_GapFade_1.0R",
        "E1_GapFade_1.5R",
        "E1_GapGo_1.0R",
        "E1_GapGo_1.5R",
        "E2_VWAP_TrendPullback_1.0R",
        "E2_VWAP_TrendPullback_1.5R",
        "E3_TightSqueeze_BO_1.0R",
        "E3_TightSqueeze_BO_1.5R",
        "E4_WideStop15_Sweep_Trend_1.0R",
        "E4_WideStop15_Sweep_Trend_1.5R",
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

        # Aggregate 1m -> 5m buckets quickly using integer minute // 5
        dates = []
        b_mins = []
        b_op = []
        b_hi = []
        b_lo = []
        b_cl = []
        b_vol = []

        cur_key = None
        for c in candles:
            ts = c[0]
            d_str = ts[:10]
            m = int(ts[11:13]) * 60 + int(ts[14:16])
            if m < 555 or m > 925:
                continue
            bm = m - (m % 5)
            key = (d_str, bm)
            if key != cur_key:
                if cur_key is not None:
                    dates.append(cur_key[0])
                    b_mins.append(cur_key[1])
                    b_op.append(co)
                    b_hi.append(ch)
                    b_lo.append(cl_)
                    b_cl.append(cc)
                    b_vol.append(cv)
                cur_key = key
                co, ch, cl_, cc, cv = float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5])
            else:
                if c[2] > ch:
                    ch = float(c[2])
                if c[3] < cl_:
                    cl_ = float(c[3])
                cc = float(c[4])
                cv += float(c[5])
        if cur_key is not None:
            dates.append(cur_key[0])
            b_mins.append(cur_key[1])
            b_op.append(co)
            b_hi.append(ch)
            b_lo.append(cl_)
            b_cl.append(cc)
            b_vol.append(cv)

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

        # Daily closes for 20-day EMA
        daily_closes = [float(cl[day_starts[k + 1] - 1]) for k in range(len(day_starts) - 1)]
        ema20_d = np.zeros(len(daily_closes))
        ema20_d[0] = daily_closes[0]
        alpha_d = 2.0 / 21.0
        for k in range(1, len(daily_closes)):
            ema20_d[k] = alpha_d * daily_closes[k] + (1.0 - alpha_d) * ema20_d[k - 1]

        for d_i in range(20, len(day_starts) - 1):
            ps, pe = day_starts[d_i - 1], day_starts[d_i]
            ds, de = day_starts[d_i], day_starts[d_i + 1]
            if pe - ps < 15 or de - ds < 20:
                continue
            cur_date = dates[ds]
            bucket = "oos" if cur_date >= split_date else "is"

            prev_c = daily_closes[d_i - 1]
            pdh = float(np.max(hi[ps:pe]))
            pdl = float(np.min(lo[ps:pe]))
            d_ema20 = float(ema20_d[d_i - 1])

            d_hi = hi[ds:de]
            d_lo = lo[ds:de]
            d_cl = cl[ds:de]
            d_op = op[ds:de]
            d_vol = vol[ds:de]
            d_mins = mins[ds:de]
            day_len = de - ds

            tp = (d_hi + d_lo + d_cl) / 3.0
            cum_v = np.cumsum(d_vol)
            vwap = np.divide(np.cumsum(tp * d_vol), cum_v, out=d_cl.copy(), where=cum_v > 0)
            rng = np.maximum(d_hi - d_lo, 1e-6)

            day_open = float(d_op[0])
            gap_pct = (day_open - prev_c) / prev_c if prev_c > 0 else 0.0

            taken = set()

            # --- E1: Gap Fade vs Gap Go (09:20-09:45) ---
            if 0.015 <= abs(gap_pct) <= 0.055 and day_len > 10:
                for j in range(1, min(7, day_len - 3)):
                    atr15 = float(np.mean(rng[max(0, j - 6):j + 1])) * 1.7
                    c5 = float(d_cl[j])
                    # Fade: Gap Up & breaks 5m[0] low, or Gap Down & breaks 5m[0] high
                    if "E1_GapFade_1.0R" not in taken:
                        if gap_pct >= 0.015 and c5 < float(d_lo[0]):
                            sl = float(np.max(d_hi[:j + 1])) + 0.3 * atr15
                            rk = abs(c5 - sl)
                            if rk > 1e-6 and rk / c5 <= 0.03:
                                for rr_s, rr_v in [("1.0R", 1.0), ("1.5R", 1.5)]:
                                    out = simulate_5m_exit(d_hi, d_lo, d_cl, d_mins, j, day_len, -1, c5, sl, c5 - rr_v * rk)
                                    if out:
                                        results[f"E1_GapFade_{rr_s}"][bucket].append(out)
                                        taken.add(f"E1_GapFade_{rr_s}")
                                taken.add("E1_GapFade_1.0R")
                        elif gap_pct <= -0.015 and c5 > float(d_hi[0]):
                            sl = float(np.min(d_lo[:j + 1])) - 0.3 * atr15
                            rk = abs(c5 - sl)
                            if rk > 1e-6 and rk / c5 <= 0.03:
                                for rr_s, rr_v in [("1.0R", 1.0), ("1.5R", 1.5)]:
                                    out = simulate_5m_exit(d_hi, d_lo, d_cl, d_mins, j, day_len, 1, c5, sl, c5 + rr_v * rk)
                                    if out:
                                        results[f"E1_GapFade_{rr_s}"][bucket].append(out)
                                        taken.add(f"E1_GapFade_{rr_s}")
                                taken.add("E1_GapFade_1.0R")

                    # Gap Go: Gap Up & breaks 5m[0] high, or Gap Down & breaks 5m[0] low
                    if "E1_GapGo_1.0R" not in taken:
                        if gap_pct >= 0.015 and c5 > float(d_hi[0]):
                            sl = float(np.min(d_lo[:j + 1])) - 0.3 * atr15
                            rk = abs(c5 - sl)
                            if rk > 1e-6 and rk / c5 <= 0.03:
                                for rr_s, rr_v in [("1.0R", 1.0), ("1.5R", 1.5)]:
                                    out = simulate_5m_exit(d_hi, d_lo, d_cl, d_mins, j, day_len, 1, c5, sl, c5 + rr_v * rk)
                                    if out:
                                        results[f"E1_GapGo_{rr_s}"][bucket].append(out)
                                        taken.add(f"E1_GapGo_{rr_s}")
                                taken.add("E1_GapGo_1.0R")
                        elif gap_pct <= -0.015 and c5 < float(d_lo[0]):
                            sl = float(np.max(d_hi[:j + 1])) + 0.3 * atr15
                            rk = abs(c5 - sl)
                            if rk > 1e-6 and rk / c5 <= 0.03:
                                for rr_s, rr_v in [("1.0R", 1.0), ("1.5R", 1.5)]:
                                    out = simulate_5m_exit(d_hi, d_lo, d_cl, d_mins, j, day_len, -1, c5, sl, c5 - rr_v * rk)
                                    if out:
                                        results[f"E1_GapGo_{rr_s}"][bucket].append(out)
                                        taken.add(f"E1_GapGo_{rr_s}")
                                taken.add("E1_GapGo_1.0R")

            # --- E2, E3, E4 (10:00 to 14:15) ---
            morn_idx = np.searchsorted(d_mins, 600)
            morn_ret = (float(d_cl[morn_idx - 1]) - day_open) / day_open if morn_idx > 2 and day_open > 0 else 0.0

            for j in range(10, day_len - 3):
                m = int(d_mins[j])
                if m < 600 or m > 855:
                    continue
                c5 = float(d_cl[j])
                h5 = float(d_hi[j])
                l5 = float(d_lo[j])
                o5 = float(d_op[j])
                vw = float(vwap[j])
                atr15 = float(np.mean(rng[j - 8:j + 1])) * 1.7
                v20 = float(np.mean(d_vol[max(0, j - 20):j]))
                rvol5 = float(d_vol[j]) / max(v20, 1.0)

                # E2: VWAP Trend Pullback (strong morning move >= 1.2%)
                if "E2_VWAP_TrendPullback_1.0R" not in taken:
                    if morn_ret >= 0.012 and l5 <= vw * 1.001 and c5 > vw and c5 > o5:
                        sl = min(l5, vw) - 1.0 * atr15
                        rk = abs(c5 - sl)
                        if rk > 1e-6 and rk / c5 <= 0.03:
                            for rr_s, rr_v in [("1.0R", 1.0), ("1.5R", 1.5)]:
                                out = simulate_5m_exit(d_hi, d_lo, d_cl, d_mins, j, day_len, 1, c5, sl, c5 + rr_v * rk)
                                if out:
                                    results[f"E2_VWAP_TrendPullback_{rr_s}"][bucket].append(out)
                            taken.add("E2_VWAP_TrendPullback_1.0R")
                    elif morn_ret <= -0.012 and h5 >= vw * 0.999 and c5 < vw and c5 < o5:
                        sl = max(h5, vw) + 1.0 * atr15
                        rk = abs(c5 - sl)
                        if rk > 1e-6 and rk / c5 <= 0.03:
                            for rr_s, rr_v in [("1.0R", 1.0), ("1.5R", 1.5)]:
                                out = simulate_5m_exit(d_hi, d_lo, d_cl, d_mins, j, day_len, -1, c5, sl, c5 - rr_v * rk)
                                if out:
                                    results[f"E2_VWAP_TrendPullback_{rr_s}"][bucket].append(out)
                            taken.add("E2_VWAP_TrendPullback_1.0R")

                # E3: 30m Tight Squeeze Breakout (6 bars range <= 0.40% then RVOL >= 2.0x break)
                if "E3_TightSqueeze_BO_1.0R" not in taken and rvol5 >= 2.0:
                    box_hi = float(np.max(d_hi[j - 6:j]))
                    box_lo = float(np.min(d_lo[j - 6:j]))
                    if box_lo > 0 and (box_hi - box_lo) / box_lo <= 0.0045:
                        if c5 > box_hi and c5 > vw:
                            sl = box_lo - 0.3 * atr15
                            rk = abs(c5 - sl)
                            if rk > 1e-6 and rk / c5 <= 0.025:
                                for rr_s, rr_v in [("1.0R", 1.0), ("1.5R", 1.5)]:
                                    out = simulate_5m_exit(d_hi, d_lo, d_cl, d_mins, j, day_len, 1, c5, sl, c5 + rr_v * rk)
                                    if out:
                                        results[f"E3_TightSqueeze_BO_{rr_s}"][bucket].append(out)
                                taken.add("E3_TightSqueeze_BO_1.0R")
                        elif c5 < box_lo and c5 < vw:
                            sl = box_hi + 0.3 * atr15
                            rk = abs(c5 - sl)
                            if rk > 1e-6 and rk / c5 <= 0.025:
                                for rr_s, rr_v in [("1.0R", 1.0), ("1.5R", 1.5)]:
                                    out = simulate_5m_exit(d_hi, d_lo, d_cl, d_mins, j, day_len, -1, c5, sl, c5 - rr_v * rk)
                                    if out:
                                        results[f"E3_TightSqueeze_BO_{rr_s}"][bucket].append(out)
                                taken.add("E3_TightSqueeze_BO_1.0R")

                # E4: Wide-Stop PDH/PDL Sweep aligned with Daily EMA20
                if "E4_WideStop15_Sweep_Trend_1.0R" not in taken:
                    if h5 > pdh and c5 < pdh and prev_c < d_ema20:
                        sl = h5 + 1.0 * atr15
                        rk = abs(c5 - sl)
                        if rk > 1e-6 and rk / c5 <= 0.03:
                            for rr_s, rr_v in [("1.0R", 1.0), ("1.5R", 1.5)]:
                                out = simulate_5m_exit(d_hi, d_lo, d_cl, d_mins, j, day_len, -1, c5, sl, c5 - rr_v * rk)
                                if out:
                                    results[f"E4_WideStop15_Sweep_Trend_{rr_s}"][bucket].append(out)
                            taken.add("E4_WideStop15_Sweep_Trend_1.0R")
                    elif l5 < pdl and c5 > pdl and prev_c > d_ema20:
                        sl = l5 - 1.0 * atr15
                        rk = abs(c5 - sl)
                        if rk > 1e-6 and rk / c5 <= 0.03:
                            for rr_s, rr_v in [("1.0R", 1.0), ("1.5R", 1.5)]:
                                out = simulate_5m_exit(d_hi, d_lo, d_cl, d_mins, j, day_len, 1, c5, sl, c5 + rr_v * rk)
                                if out:
                                    results[f"E4_WideStop15_Sweep_Trend_{rr_s}"][bucket].append(out)
                            taken.add("E4_WideStop15_Sweep_Trend_1.0R")

        if (idx_f + 1) % 200 == 0:
            print(f"Processed {idx_f + 1}/{len(avail_files)} stocks...", flush=True)

    summary = {
        "stocks_tested": len(avail_files),
        "total_days": len(sorted_dates),
        "split_date_oos": split_date,
        "friction_pct": round(FRICTION_PCT * 100, 3),
        "strategies": {},
    }
    print("\n=== INTRADAY SCOPE DISCOVERY (MIS 0.06% Friction) ===")
    for cname in configs:
        s_is = summarize(results[cname]["is"])
        s_oos = summarize(results[cname]["oos"])
        summary["strategies"][cname] = {"in_sample": s_is, "out_of_sample": s_oos}
        print(
            f"{cname:32s} | IS: n={s_is.get('n',0):5d} WR={s_is.get('wr_pct',0):5.1f}% PF={s_is.get('pf',0):5.2f} E(R)={s_is.get('e_r',0):+6.3f} "
            f"| OOS: n={s_oos.get('n',0):5d} WR={s_oos.get('wr_pct',0):5.1f}% PF={s_oos.get('pf',0):5.2f} E(R)={s_oos.get('e_r',0):+6.3f}"
        )

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
