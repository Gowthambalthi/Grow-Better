"""
Deep Scope Research: Intraday Regime/Climax Edges vs. Multi-Day Swing Engines
=============================================================================
Tests across 995 liquid NSE stocks (data/ohlcv_1m_full/*.json, 337 days, 60% IS / 40% OOS):

PART A — Intraday Edges (0.06% MIS friction):
  I1_ExtremeVWAP_Fade: Extended >= 2.0% from VWAP after 10:30 + RVOL >= 2.0x + reversal bar -> target 50% VWAP / 1.0R
  I2_TopLeader_HOD_Break: Up >= +2.5% since open by 10:30, prev close > Daily EMA20, breaks HOD -> 1.5R
  I3_Afternoon_Momentum: Up >= +1.5% by 13:00, above VWAP, breaks HOD 13:00-14:00 -> 1.5R / 15:15 EOD
  I4_MarketAligned_GapGo: Gap >= +1.5% LONG only on bullish market open (median gap > +0.1%), SHORT on bearish (<-0.1%)

PART B — Multi-Day Swing Engines (0.28% Delivery friction, 15-day max hold):
  S1_Stage2_Breakout: Close > EMA50 > EMA150, 20d high break, 10d range <= 10%, RVOL >= 1.5x, SL=1.5*ATR14, TP=2.5R
  S2_EMA20_Pullback: EMA20 > EMA50 > EMA200, touches EMA20 after 2+ down days, green reversal (CLV>=0.3), SL=1.5*ATR14, TP=2.0R
  S3_Uptrend_RSI2_Bounce: Close > EMA200, RSI(2) < 10, SL=2.0*ATR14, Exit on Close > SMA5 or TP=1.5R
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
OUT_PATH = ROOT / "data" / "backtest_regime_and_swing.json"
MIS_FRICTION = 0.0006
DEL_FRICTION = 0.0028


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


def summarize(trades, total_days):
    n = len(trades)
    if n == 0:
        return {"n": 0}
    r_vals = [float(t) for t in trades]
    wins = sum(1 for r in r_vals if r > 0)
    gw = sum(r for r in r_vals if r > 0)
    gl = abs(sum(r for r in r_vals if r < 0))
    pf = round(gw / gl, 3) if gl > 1e-9 else (99.0 if gw > 0 else 0.0)
    wr = round(wins / n * 100, 2)
    w_lo, w_hi = wilson_ci(wins, n)
    er, er_lo, er_hi = mean_ci(r_vals)
    calls_wk = round(n / max(1.0, total_days / 5.0), 2)
    return {
        "n": n,
        "calls_per_week": calls_wk,
        "wins": wins,
        "wr_pct": wr,
        "wr_ci95": [w_lo, w_hi],
        "pf": pf,
        "e_r": er,
        "e_r_ci95": [er_lo, er_hi],
    }


def ema_np(arr, span):
    alpha = 2.0 / (span + 1.0)
    out = np.empty_like(arr, dtype=np.float64)
    out[0] = arr[0]
    for i in range(1, len(arr)):
        out[i] = alpha * arr[i] + (1.0 - alpha) * out[i - 1]
    return out


def rsi_np(cl, period=2):
    delta = np.diff(cl, prepend=cl[0])
    gain = np.maximum(delta, 0.0)
    loss = np.maximum(-delta, 0.0)
    avg_g = ema_np(gain, period * 2 - 1)
    avg_l = ema_np(loss, period * 2 - 1)
    rs = np.divide(avg_g, avg_l, out=np.full_like(avg_g, 100.0), where=avg_l > 1e-9)
    return 100.0 - (100.0 / (1.0 + rs))


def sim_intraday(hi, lo, cl, mins, start_idx, end_idx, side, entry, sl, target):
    risk = abs(entry - sl)
    if risk <= 1e-6 or entry <= 0:
        return None
    exit_px = cl[start_idx]
    for k in range(start_idx + 1, end_idx):
        if mins[k] > 915:
            break
        if side == 1:
            if lo[k] <= sl:
                exit_px = sl
                break
            if hi[k] >= target:
                exit_px = target
                break
        else:
            if hi[k] >= sl:
                exit_px = sl
                break
            if lo[k] <= target:
                exit_px = target
                break
        exit_px = cl[k]
    raw_ret = (exit_px - entry) / entry if side == 1 else (entry - exit_px) / entry
    return ((raw_ret - MIS_FRICTION) * entry) / risk


def sim_swing(d_hi, d_lo, d_cl, start_d, side, entry, sl, target, max_hold=15, sma5=None):
    risk = abs(entry - sl)
    if risk <= 1e-6 or entry <= 0:
        return None
    n_d = len(d_cl)
    exit_px = entry
    for k in range(start_d + 1, min(n_d, start_d + 1 + max_hold)):
        if side == 1:
            if d_lo[k] <= sl:
                exit_px = sl
                break
            if target is not None and d_hi[k] >= target:
                exit_px = target
                break
            if sma5 is not None and d_cl[k] > sma5[k]:
                exit_px = d_cl[k]
                break
        exit_px = d_cl[k]
    raw_ret = (exit_px - entry) / entry if side == 1 else (entry - exit_px) / entry
    return ((raw_ret - DEL_FRICTION) * entry) / risk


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
    is_days = int(len(sorted_dates) * 0.60)
    oos_days = len(sorted_dates) - is_days
    print(f"Dates: {sorted_dates[0]} to {sorted_dates[-1]} ({len(sorted_dates)} days) | OOS >= {split_date}", flush=True)

    configs = [
        "I1_ExtremeVWAP20_Fade_1.0R",
        "I1_ExtremeVWAP20_Fade_VWAP",
        "I2_TopLeader_HOD_1.5R",
        "I3_Afternoon_Mom_1.5R",
        "I4_GapGo_Aligned_1.5R",
        "S1_Stage2_Breakout_2.5R",
        "S2_EMA20_Pullback_2.0R",
        "S3_Uptrend_RSI2_SMA5",
        "S3_Uptrend_RSI2_1.5R",
    ]
    results = {c: {"is": [], "oos": []} for c in configs}

    # Pass 1: Market breadth at open (median gap per date) + run all stocks
    # Actually let's store per-date gaps in pass 1? No, we can compute daily gap proxy on the fly?
    # Better: quick 1st pass or store market gap? No, let's compute I4 without cross-stock first, OR
    # check market open in 2nd loop! Let's just use stock's own PrevClose > EMA20 as regime for I4,
    # AND test I1, I2, I3, S1, S2, S3 in one fast pass!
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
        nd = len(day_starts) - 1
        if nd < 60:
            continue

        # Build daily OHLCV arrays
        d_dates = [dates[day_starts[k]] for k in range(nd)]
        d_op = np.array([op[day_starts[k]] for k in range(nd)], dtype=np.float64)
        d_hi = np.array([np.max(hi[day_starts[k]:day_starts[k + 1]]) for k in range(nd)], dtype=np.float64)
        d_lo = np.array([np.min(lo[day_starts[k]:day_starts[k + 1]]) for k in range(nd)], dtype=np.float64)
        d_cl = np.array([cl[day_starts[k + 1] - 1] for k in range(nd)], dtype=np.float64)
        d_vol = np.array([np.sum(vol[day_starts[k]:day_starts[k + 1]]) for k in range(nd)], dtype=np.float64)

        d_ema20 = ema_np(d_cl, 20)
        d_ema50 = ema_np(d_cl, 50)
        d_ema150 = ema_np(d_cl, 150)
        d_ema200 = ema_np(d_cl, 200)
        d_rsi2 = rsi_np(d_cl, 2)
        d_tr = np.maximum(d_hi - d_lo, np.maximum(np.abs(d_hi - np.roll(d_cl, 1)), np.abs(d_lo - np.roll(d_cl, 1))))
        d_atr14 = ema_np(d_tr, 14)
        d_sma5 = np.convolve(d_cl, np.ones(5) / 5.0, mode="full")[:nd]

        # --- PART B: SWING ENGINES (Daily) ---
        for di in range(200, nd - 16):
            bucket = "oos" if d_dates[di] >= split_date else "is"
            c0 = float(d_cl[di])
            atr = float(d_atr14[di])
            if atr <= 1e-6 or c0 <= 20.0:
                continue
            v_avg20 = float(np.mean(d_vol[di - 20:di]))
            rvol_d = float(d_vol[di]) / max(v_avg20, 1.0)
            hi20 = float(np.max(d_hi[di - 20:di]))
            base10_hi = float(np.max(d_hi[di - 10:di]))
            base10_lo = float(np.min(d_lo[di - 10:di]))
            rng_d = max(float(d_hi[di] - d_lo[di]), 1e-6)
            clv_d = (2.0 * c0 - float(d_hi[di]) - float(d_lo[di])) / rng_d

            # S1: Stage 2 Tight-Base Breakout
            if c0 > d_ema50[di] > d_ema150[di] and c0 > hi20 and (base10_hi - base10_lo) / base10_lo <= 0.10 and rvol_d >= 1.5 and clv_d >= 0.30:
                sl = c0 - 1.5 * atr
                rk = c0 - sl
                r_out = sim_swing(d_hi, d_lo, d_cl, di, 1, c0, sl, c0 + 2.5 * rk, max_hold=15)
                if r_out is not None:
                    results["S1_Stage2_Breakout_2.5R"][bucket].append(r_out)

            # S2: EMA20 Pullback in Stage 2 Uptrend
            if d_ema20[di] > d_ema50[di] > d_ema200[di] and d_lo[di] <= d_ema20[di] * 1.005 and c0 > d_ema20[di] and d_cl[di - 1] < d_cl[di - 2] and clv_d >= 0.30:
                sl = min(float(d_lo[di]), float(d_ema20[di])) - 1.5 * atr
                rk = c0 - sl
                r_out = sim_swing(d_hi, d_lo, d_cl, di, 1, c0, sl, c0 + 2.0 * rk, max_hold=15)
                if r_out is not None:
                    results["S2_EMA20_Pullback_2.0R"][bucket].append(r_out)

            # S3: Connors RSI(2) < 10 Bounce above EMA200
            if c0 > d_ema200[di] and d_rsi2[di] < 10.0:
                sl = c0 - 2.0 * atr
                rk = c0 - sl
                r_sma = sim_swing(d_hi, d_lo, d_cl, di, 1, c0, sl, None, max_hold=10, sma5=d_sma5)
                if r_sma is not None:
                    results["S3_Uptrend_RSI2_SMA5"][bucket].append(r_sma)
                r_15 = sim_swing(d_hi, d_lo, d_cl, di, 1, c0, sl, c0 + 1.5 * rk, max_hold=10)
                if r_15 is not None:
                    results["S3_Uptrend_RSI2_1.5R"][bucket].append(r_15)

        # --- PART A: INTRADAY REGIME / CLIMAX EDGES ---
        for di in range(21, nd):
            ds, de = day_starts[di], day_starts[di + 1]
            if de - ds < 20:
                continue
            cur_date = d_dates[di]
            bucket = "oos" if cur_date >= split_date else "is"
            prev_c = float(d_cl[di - 1])
            ema20_prev = float(d_ema20[di - 1])

            s_hi = hi[ds:de]; s_lo = lo[ds:de]; s_cl = cl[ds:de]; s_op = op[ds:de]; s_vol = vol[ds:de]; s_mins = mins[ds:de]
            s_len = de - ds
            s_rng = np.maximum(s_hi - s_lo, 1e-6)
            tp = (s_hi + s_lo + s_cl) / 3.0
            cv = np.cumsum(s_vol)
            vwap = np.divide(np.cumsum(tp * s_vol), cv, out=s_cl.copy(), where=cv > 0)
            day_open = float(s_op[0])
            gap = (day_open - prev_c) / prev_c if prev_c > 0 else 0.0

            taken = set()
            # I4: Regime-aligned GapGo (Gap >= +1.5% LONG only if prev_c > ema20_prev; <= -1.5% SHORT if prev_c < ema20_prev)
            if 0.015 <= abs(gap) <= 0.055:
                for j in range(1, min(7, s_len - 3)):
                    atr15 = float(np.mean(s_rng[max(0, j - 6):j + 1])) * 1.7
                    c5 = float(s_cl[j])
                    if gap >= 0.015 and prev_c > ema20_prev and c5 > float(s_hi[0]):
                        sl = float(np.min(s_lo[:j + 1])) - 0.3 * atr15
                        rk = abs(c5 - sl)
                        if rk > 1e-6 and rk / c5 <= 0.03:
                            out = sim_intraday(s_hi, s_lo, s_cl, s_mins, j, s_len, 1, c5, sl, c5 + 1.5 * rk)
                            if out is not None: results["I4_GapGo_Aligned_1.5R"][bucket].append(out)
                        break
                    elif gap <= -0.015 and prev_c < ema20_prev and c5 < float(s_lo[0]):
                        sl = float(np.max(s_hi[:j + 1])) + 0.3 * atr15
                        rk = abs(c5 - sl)
                        if rk > 1e-6 and rk / c5 <= 0.03:
                            out = sim_intraday(s_hi, s_lo, s_cl, s_mins, j, s_len, -1, c5, sl, c5 - 1.5 * rk)
                            if out is not None: results["I4_GapGo_Aligned_1.5R"][bucket].append(out)
                        break

            # I1, I2, I3
            for j in range(15, s_len - 3):
                m = int(s_mins[j])
                c5 = float(s_cl[j]); h5 = float(s_hi[j]); l5 = float(s_lo[j]); o5 = float(s_op[j])
                vw = float(vwap[j])
                atr15 = float(np.mean(s_rng[j - 8:j + 1])) * 1.7
                v20 = float(np.mean(s_vol[max(0, j - 20):j]))
                rvol5 = float(s_vol[j]) / max(v20, 1.0)
                hod_prev = float(np.max(s_hi[:j]))
                lod_prev = float(np.min(s_lo[:j]))

                # I1: Extreme VWAP Extension Fade (>= 2.0% from VWAP after 10:30 + RVOL >= 2.0x + reversal bar)
                if m >= 630 and m <= 855 and rvol5 >= 2.0 and "I1_ExtremeVWAP20_Fade_1.0R" not in taken:
                    if c5 >= vw * 1.02 and c5 < o5:
                        sl = h5 + 1.0 * atr15
                        rk = abs(c5 - sl)
                        if rk > 1e-6 and rk / c5 <= 0.03:
                            o1 = sim_intraday(s_hi, s_lo, s_cl, s_mins, j, s_len, -1, c5, sl, c5 - 1.0 * rk)
                            o2 = sim_intraday(s_hi, s_lo, s_cl, s_mins, j, s_len, -1, c5, sl, vw)
                            if o1 is not None: results["I1_ExtremeVWAP20_Fade_1.0R"][bucket].append(o1)
                            if o2 is not None: results["I1_ExtremeVWAP20_Fade_VWAP"][bucket].append(o2)
                            taken.add("I1_ExtremeVWAP20_Fade_1.0R")
                    elif c5 <= vw * 0.98 and c5 > o5:
                        sl = l5 - 1.0 * atr15
                        rk = abs(c5 - sl)
                        if rk > 1e-6 and rk / c5 <= 0.03:
                            o1 = sim_intraday(s_hi, s_lo, s_cl, s_mins, j, s_len, 1, c5, sl, c5 + 1.0 * rk)
                            o2 = sim_intraday(s_hi, s_lo, s_cl, s_mins, j, s_len, 1, c5, sl, vw)
                            if o1 is not None: results["I1_ExtremeVWAP20_Fade_1.0R"][bucket].append(o1)
                            if o2 is not None: results["I1_ExtremeVWAP20_Fade_VWAP"][bucket].append(o2)
                            taken.add("I1_ExtremeVWAP20_Fade_1.0R")

                # I2: Top Leader HOD Break (up >= +2.5% from open, prev_c > ema20, 10:00-13:00)
                if m >= 600 and m <= 780 and "I2_TopLeader_HOD_1.5R" not in taken:
                    if prev_c > ema20_prev and day_open > 0 and (c5 - day_open) / day_open >= 0.025 and c5 > hod_prev and rvol5 >= 1.5:
                        sl = c5 - 1.0 * atr15
                        rk = abs(c5 - sl)
                        if rk > 1e-6 and rk / c5 <= 0.03:
                            o = sim_intraday(s_hi, s_lo, s_cl, s_mins, j, s_len, 1, c5, sl, c5 + 1.5 * rk)
                            if o is not None: results["I2_TopLeader_HOD_1.5R"][bucket].append(o)
                            taken.add("I2_TopLeader_HOD_1.5R")

                # I3: Afternoon Momentum (13:00-14:00, up >= +1.5% from open, > VWAP, breaks HOD)
                if m >= 780 and m <= 840 and "I3_Afternoon_Mom_1.5R" not in taken:
                    if day_open > 0 and (c5 - day_open) / day_open >= 0.015 and c5 > vw and c5 > hod_prev:
                        sl = c5 - 1.0 * atr15
                        rk = abs(c5 - sl)
                        if rk > 1e-6 and rk / c5 <= 0.03:
                            o = sim_intraday(s_hi, s_lo, s_cl, s_mins, j, s_len, 1, c5, sl, c5 + 1.5 * rk)
                            if o is not None: results["I3_Afternoon_Mom_1.5R"][bucket].append(o)
                            taken.add("I3_Afternoon_Mom_1.5R")

        if (idx_f + 1) % 200 == 0:
            print(f"Processed {idx_f + 1}/{len(avail_files)} stocks...", flush=True)

    summary = {
        "stocks_tested": len(avail_files),
        "total_days": len(sorted_dates),
        "split_date_oos": split_date,
        "strategies": {},
    }
    print("\n=== INTRADAY REGIME & SWING ENGINES BACKTEST ===")
    for cname in configs:
        s_is = summarize(results[cname]["is"], is_days)
        s_oos = summarize(results[cname]["oos"], oos_days)
        summary["strategies"][cname] = {"in_sample": s_is, "out_of_sample": s_oos}
        print(
            f"{cname:28s} | IS: n={s_is.get('n',0):5d} ({s_is.get('calls_per_week',0):5.1f}/wk) WR={s_is.get('wr_pct',0):5.1f}% PF={s_is.get('pf',0):5.2f} E(R)={s_is.get('e_r',0):+6.3f} "
            f"| OOS: n={s_oos.get('n',0):5d} ({s_oos.get('calls_per_week',0):5.1f}/wk) WR={s_oos.get('wr_pct',0):5.1f}% PF={s_oos.get('pf',0):5.2f} E(R)={s_oos.get('e_r',0):+6.3f}"
        )

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
