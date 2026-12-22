"""
High-Win-Rate 5m + 1m Confirmation Research Backtest
=====================================================
Tests vectorized across 995 liquid NSE stocks (data/ohlcv_1m_full/*.json)
to find confirmations that achieve HIGH Win Rate (>50-55%+) and Positive OOS PF (>1.0).

Confirmations tested (all at 1m resolution, 09:30-14:45 IST, 0.06% MIS friction):
1. M1_WithTrend_Sweep: PDL LONG only if 5m EMA20 > EMA50; PDH SHORT only if 5m EMA20 < EMA50 + 1m CHoCH
2. M2_TwoBar_1mConfirm: 2 consecutive 1m closes back inside PDH/PDL + 2nd bar breaks 1st bar's low/high
3. M3_ShallowHunt_1mCHoCH: Sweep overshoot <= 0.30% past PDH/PDL (true stop-hunt, not runaway breakout) + 1m CHoCH
4. M4_Overextended_VWAP_Rev: Price >= 0.5% away from VWAP + 1m Delta Flip + 1m CHoCH
5. M5_DeltaDivergence_1m: 5-bar rolling delta negative while price pokes PDH (positive while poking PDL) + 1m close inside
6. M6_Morning_Shallow_WithTrend: 09:30-11:30 + With-Trend (EMA20 vs EMA50) + Shallow <= 0.30% + 1m CHoCH
7. M7_Breakout_2mHold: Real Breakout Continuation (break & hold 2m outside PDH/PDL + RVOL >= 2.0x + CLV aligned)

Tested at 0.8R, 1.0R, and 1.5R targets.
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
OUT_PATH = ROOT / "data" / "backtest_5m_1m_high_wr.json"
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


def ema_np(arr, span):
    alpha = 2.0 / (span + 1.0)
    out = np.empty_like(arr, dtype=np.float64)
    out[0] = arr[0]
    for i in range(1, len(arr)):
        out[i] = alpha * arr[i] + (1.0 - alpha) * out[i - 1]
    return out


def simulate_1m_exit(hi, lo, cl, mins, start_idx, end_idx, side, entry, sl, target):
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
    print(f"Available 1m files: {len(avail_files)}", flush=True)

    sample_dates = set()
    for _, fp in avail_files[:5]:
        d = orjson.loads(fp.read_bytes())
        for row in d.get("candles", []):
            sample_dates.add(row[0][:10])
    sorted_dates = sorted(sample_dates)
    split_date = sorted_dates[int(len(sorted_dates) * 0.60)]
    print(f"Dates: {sorted_dates[0]} to {sorted_dates[-1]} ({len(sorted_dates)} days) | OOS >= {split_date}", flush=True)

    configs = [
        "M1_WithTrend_1mCHoCH_0.8R",
        "M1_WithTrend_1mCHoCH_1.0R",
        "M1_WithTrend_1mCHoCH_1.5R",
        "M2_TwoBar_1mConfirm_0.8R",
        "M2_TwoBar_1mConfirm_1.0R",
        "M2_TwoBar_1mConfirm_1.5R",
        "M3_Shallow030_1mCHoCH_0.8R",
        "M3_Shallow030_1mCHoCH_1.0R",
        "M3_Shallow030_1mCHoCH_1.5R",
        "M4_ExtVWAP05_1mDelta_1.0R",
        "M4_ExtVWAP05_1mDelta_1.5R",
        "M5_DeltaDiv_1.0R",
        "M5_DeltaDiv_1.5R",
        "M6_Morn_Shallow_WithTrend_0.8R",
        "M6_Morn_Shallow_WithTrend_1.0R",
        "M6_Morn_Shallow_WithTrend_1.5R",
        "M7_Breakout_2mHold_Vol20_0.8R",
        "M7_Breakout_2mHold_Vol20_1.0R",
        "M7_Breakout_2mHold_Vol20_1.5R",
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

        n = len(candles)
        dates = [c[0][:10] for c in candles]
        mins = np.array([int(c[0][11:13]) * 60 + int(c[0][14:16]) for c in candles], dtype=np.int32)
        op = np.array([c[1] for c in candles], dtype=np.float64)
        hi = np.array([c[2] for c in candles], dtype=np.float64)
        lo = np.array([c[3] for c in candles], dtype=np.float64)
        cl = np.array([c[4] for c in candles], dtype=np.float64)
        vol = np.array([c[5] for c in candles], dtype=np.float64)

        # Whole-series fast indicators (100-bar 1m EMA ~ 5m EMA20, 250-bar 1m EMA ~ 5m EMA50)
        ema_fast = ema_np(cl, 100)
        ema_slow = ema_np(cl, 250)
        rng_all = np.maximum(hi - lo, 1e-6)
        clv_all = (2.0 * cl - hi - lo) / rng_all
        delta_all = clv_all * vol

        day_starts = [0]
        for i in range(1, n):
            if dates[i] != dates[i - 1]:
                day_starts.append(i)
        day_starts.append(n)

        for d_i in range(1, len(day_starts) - 1):
            ps, pe = day_starts[d_i - 1], day_starts[d_i]
            ds, de = day_starts[d_i], day_starts[d_i + 1]
            if pe - ps < 60 or de - ds < 60:
                continue
            cur_date = dates[ds]
            bucket = "oos" if cur_date >= split_date else "is"

            pdh = float(np.max(hi[ps:pe]))
            pdl = float(np.min(lo[ps:pe]))
            if pdh <= 0 or pdl <= 0 or pdh <= pdl:
                continue

            d_hi = hi[ds:de]
            d_lo = lo[ds:de]
            d_cl = cl[ds:de]
            d_op = op[ds:de]
            d_vol = vol[ds:de]
            d_mins = mins[ds:de]
            d_ef = ema_fast[ds:de]
            d_es = ema_slow[ds:de]
            d_clv = clv_all[ds:de]
            d_delta = delta_all[ds:de]
            d_rng = rng_all[ds:de]
            day_len = de - ds

            tp = (d_hi + d_lo + d_cl) / 3.0
            cum_v = np.cumsum(d_vol)
            vwap = np.divide(np.cumsum(tp * d_vol), cum_v, out=d_cl.copy(), where=cum_v > 0)

            # Find candidate bars where price is near/past PDH or PDL between 09:30 and 14:45
            cand_mask = (d_mins >= 570) & (d_mins <= 885) & ((d_hi >= pdh * 0.999) | (d_lo <= pdl * 1.001))
            cand_idxs = np.where(cand_mask)[0]
            if len(cand_idxs) == 0:
                continue

            taken = set()
            for j in cand_idxs:
                if j < 20 or j >= day_len - 5:
                    continue
                m = int(d_mins[j])
                c1 = float(d_cl[j])
                h1 = float(d_hi[j])
                l1 = float(d_lo[j])
                v20 = float(np.mean(d_vol[j - 20:j]))
                rvol1 = float(d_vol[j]) / max(v20, 1.0)
                clv1 = float(d_clv[j])
                atr5 = float(np.mean(d_rng[j - 14:j + 1])) * 2.2
                w5_hi = float(np.max(d_hi[j - 4:j + 1]))
                w5_lo = float(np.min(d_lo[j - 4:j + 1]))

                # --- A) REVERSAL SWEEP SETUPS ---
                side = 0
                overshoot = 0.0
                sweep_ext = 0.0
                if w5_hi > pdh and c1 < pdh and (h1 > pdh or d_hi[j - 1] > pdh or d_hi[j - 2] > pdh):
                    side = -1
                    sweep_ext = w5_hi
                    overshoot = (w5_hi - pdh) / pdh
                elif w5_lo < pdl and c1 > pdl and (l1 < pdl or d_lo[j - 1] < pdl or d_lo[j - 2] < pdl):
                    side = 1
                    sweep_ext = w5_lo
                    overshoot = (pdl - w5_lo) / pdl

                if side != 0:
                    sl = sweep_ext + 0.5 * atr5 if side == -1 else sweep_ext - 0.5 * atr5
                    risk = abs(c1 - sl)
                    if risk > 1e-6 and risk / c1 <= 0.025:
                        with_trend = (side == 1 and d_ef[j] > d_es[j]) or (side == -1 and d_ef[j] < d_es[j])
                        choch = (side == -1 and c1 < float(np.min(d_lo[j - 3:j]))) or (side == 1 and c1 > float(np.max(d_hi[j - 3:j])))
                        two_bar = (
                            (side == -1 and d_cl[j - 1] < pdh and c1 < d_lo[j - 1] and d_hi[j - 2] > pdh)
                            or (side == 1 and d_cl[j - 1] > pdl and c1 > d_hi[j - 1] and d_lo[j - 2] < pdl)
                        )
                        shallow = overshoot <= 0.0030
                        delta_flip = (rvol1 >= 1.5) and ((side == -1 and clv1 <= -0.35) or (side == 1 and clv1 >= 0.35))
                        vw = float(vwap[j])
                        ext_vwap = (side == -1 and c1 >= vw * 1.005) or (side == 1 and c1 <= vw * 0.995)
                        d5_sum = float(np.sum(d_delta[j - 4:j + 1]))
                        delta_div = (side == -1 and d5_sum < 0 and c1 < d_op[j]) or (side == 1 and d5_sum > 0 and c1 > d_op[j])

                        def rec(cname, rr):
                            if cname in taken:
                                return
                            tgt = c1 + side * rr * risk
                            out = simulate_1m_exit(d_hi, d_lo, d_cl, d_mins, j, day_len, side, c1, sl, tgt)
                            if out:
                                results[cname][bucket].append(out)
                                taken.add(cname)

                        if with_trend and choch:
                            rec("M1_WithTrend_1mCHoCH_0.8R", 0.8)
                            rec("M1_WithTrend_1mCHoCH_1.0R", 1.0)
                            rec("M1_WithTrend_1mCHoCH_1.5R", 1.5)
                        if two_bar:
                            rec("M2_TwoBar_1mConfirm_0.8R", 0.8)
                            rec("M2_TwoBar_1mConfirm_1.0R", 1.0)
                            rec("M2_TwoBar_1mConfirm_1.5R", 1.5)
                        if shallow and choch:
                            rec("M3_Shallow030_1mCHoCH_0.8R", 0.8)
                            rec("M3_Shallow030_1mCHoCH_1.0R", 1.0)
                            rec("M3_Shallow030_1mCHoCH_1.5R", 1.5)
                        if ext_vwap and delta_flip:
                            rec("M4_ExtVWAP05_1mDelta_1.0R", 1.0)
                            rec("M4_ExtVWAP05_1mDelta_1.5R", 1.5)
                        if delta_div:
                            rec("M5_DeltaDiv_1.0R", 1.0)
                            rec("M5_DeltaDiv_1.5R", 1.5)
                        if m <= 690 and shallow and with_trend and choch:
                            rec("M6_Morn_Shallow_WithTrend_0.8R", 0.8)
                            rec("M6_Morn_Shallow_WithTrend_1.0R", 1.0)
                            rec("M6_Morn_Shallow_WithTrend_1.5R", 1.5)

                # --- B) BREAKOUT CONTINUATION (2m Hold outside PDH/PDL + Vol >= 2.0x) ---
                bo_side = 0
                if d_cl[j - 1] > pdh and c1 > pdh and d_lo[j - 1] <= pdh * 1.003 and rvol1 >= 2.0 and clv1 >= 0.40:
                    bo_side = 1
                    bo_sl = pdh - 0.5 * atr5
                elif d_cl[j - 1] < pdl and c1 < pdl and d_hi[j - 1] >= pdl * 0.997 and rvol1 >= 2.0 and clv1 <= -0.40:
                    bo_side = -1
                    bo_sl = pdl + 0.5 * atr5

                if bo_side != 0:
                    bo_risk = abs(c1 - bo_sl)
                    if bo_risk > 1e-6 and bo_risk / c1 <= 0.025:
                        for rr_lbl, rr_val in [("0.8R", 0.8), ("1.0R", 1.0), ("1.5R", 1.5)]:
                            cname = f"M7_Breakout_2mHold_Vol20_{rr_lbl}"
                            if cname not in taken:
                                tgt = c1 + bo_side * rr_val * bo_risk
                                out = simulate_1m_exit(d_hi, d_lo, d_cl, d_mins, j, day_len, bo_side, c1, bo_sl, tgt)
                                if out:
                                    results[cname][bucket].append(out)
                                    taken.add(cname)

        if (idx_f + 1) % 200 == 0:
            print(f"Processed {idx_f + 1}/{len(avail_files)} stocks...", flush=True)

    summary = {
        "stocks_tested": len(avail_files),
        "total_days": len(sorted_dates),
        "split_date_oos": split_date,
        "friction_pct": round(FRICTION_PCT * 100, 3),
        "strategies": {},
    }
    print("\n=== HIGH-WR 5m + 1m CONFIRMATION BACKTEST (MIS 0.06% Friction) ===")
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
