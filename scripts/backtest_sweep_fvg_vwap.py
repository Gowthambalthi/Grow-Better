"""
Liquidity Sweep + FVG + VWAP Reversal Backtest (995 Liquid NSE Stocks, 337 Days)
=================================================================================
Tests the exact 3-step SMC model on 1-minute and 5-minute charts (0.06% MIS friction):
- Levels: PDH, PDL, First-15m Opening Range High/Low (ORB15H, ORB15L)
- Sweep: Price pokes beyond level and snaps back inside
- FVG: 3-candle Fair Value Gap formed on 1m or 5m during/right after the snap-back
    Bearish FVG: hi[i] < lo[i-2]  -> zone [hi[i], lo[i-2]]
    Bullish FVG: lo[i] > hi[i-2]  -> zone [hi[i-2], lo[i]]
- Entry: Price pulls back / retests into the FVG zone within 10 bars
- SL: Extreme of the swept wick (+ small 0.05% buffer)
- Targets tested: VWAP, 1.5R, 2.0R
- Windows tested:
    AllDay: 09:30-14:45
    Killzone: 09:30-10:45 and 13:45-14:45 (avoiding 11:30-13:30 midday chop)
- Variants:
    1. 1m Sweep + 1m FVG Retest (Target = 2.0R, 1.5R, VWAP)
    2. 5m Sweep + 5m FVG Retest (Target = 2.0R, 1.5R, VWAP)
    3. 1m Sweep + 1m FVG Retest + Delta Flip inside FVG (Killzone vs AllDay)
    4. 5m Sweep + 5m FVG Retest + Delta Flip inside FVG (Killzone vs AllDay)
"""

import json
import math
from pathlib import Path

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
OHLCV_1M_DIR = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_sweep_fvg_vwap.json"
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


def summarize(trades, total_days):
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
    calls_day = round(n / max(1.0, total_days), 2)
    return {
        "n": n,
        "calls_per_day": calls_day,
        "wins": wins,
        "wr_pct": wr,
        "wr_ci95": [w_lo, w_hi],
        "pf": pf,
        "e_r": er,
        "e_r_ci95": [er_lo, er_hi],
        "eod_pct": eod_pct,
    }


def sim_exit(hi, lo, cl, mins, start_idx, end_idx, side, entry, sl, target):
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
    return (((raw_ret - FRICTION_PCT) * entry) / risk, reason)


def in_killzone(m):
    return (570 <= m <= 645) or (825 <= m <= 885)  # 09:30-10:45 or 13:45-14:45


def run_tf_fvg(d_hi, d_lo, d_cl, d_op, d_vol, d_mins, vwap, pdh, pdl, orb_h, orb_l, bucket, results, prefix, max_retest=8):
    n = len(d_cl)
    if n < 15:
        return
    levels_hi = [pdh] + ([orb_h] if orb_h > 0 else [])
    levels_lo = [pdl] + ([orb_l] if orb_l > 0 else [])

    taken = set()
    # Scan for FVG at bar i (formed by i-2, i-1, i) after a sweep in [i-3 .. i]
    for i in range(5, n - 4):
        m = int(d_mins[i])
        if m < 570 or m > 885:
            continue

        # Check Bearish FVG: hi[i] < lo[i-2]
        side = 0
        fvg_lo = 0.0
        fvg_hi = 0.0
        sweep_ext = 0.0

        if d_hi[i] < d_lo[i - 2]:
            # Did bars [i-3..i-1] sweep PDH or ORB15H?
            recent_hi = float(np.max(d_hi[max(0, i - 3):i + 1]))
            for lvl in levels_hi:
                if recent_hi > lvl and d_cl[i] < lvl:
                    side = -1
                    fvg_lo = float(d_hi[i])
                    fvg_hi = float(d_lo[i - 2])
                    sweep_ext = recent_hi * 1.0005
                    break
        # Check Bullish FVG: lo[i] > hi[i-2]
        if side == 0 and d_lo[i] > d_hi[i - 2]:
            recent_lo = float(np.min(d_lo[max(0, i - 3):i + 1]))
            for lvl in levels_lo:
                if recent_lo < lvl and d_cl[i] > lvl:
                    side = 1
                    fvg_lo = float(d_hi[i - 2])
                    fvg_hi = float(d_lo[i])
                    sweep_ext = recent_lo * 0.9995
                    break

        if side == 0 or fvg_hi <= fvg_lo:
            continue

        # Wait for retest into FVG zone in next 1..max_retest bars
        for r_idx in range(i + 1, min(n - 2, i + 1 + max_retest)):
            rm = int(d_mins[r_idx])
            if rm > 885:
                break
            rh = float(d_hi[r_idx])
            rl = float(d_lo[r_idx])
            rc = float(d_cl[r_idx])
            ro = float(d_op[r_idx])

            # Invalidated if price already blew past sweep_ext before retest
            if (side == -1 and rh >= sweep_ext) or (side == 1 and rl <= sweep_ext):
                break

            touched = (side == -1 and rh >= fvg_lo and rc < sweep_ext) or (side == 1 and rl <= fvg_hi and rc > sweep_ext)
            if not touched:
                continue

            entry = rc
            rk = abs(entry - sweep_ext)
            if rk <= 1e-6 or rk / entry > 0.025:
                break

            # Delta proxy on retest bar (opposing close inside FVG)
            rng_r = max(rh - rl, 1e-6)
            clv_r = (2.0 * rc - rh - rl) / rng_r
            delta_ok = (side == -1 and clv_r <= -0.20) or (side == 1 and clv_r >= 0.20)
            kz = in_killzone(rm)

            vw = float(vwap[r_idx])
            vw_ok = (side == -1 and vw < entry - 0.3 * rk) or (side == 1 and vw > entry + 0.3 * rk)

            def rec(tag, tgt):
                cname = f"{prefix}_{tag}"
                if cname not in taken:
                    out = sim_exit(d_hi, d_lo, d_cl, d_mins, r_idx, n, side, entry, sweep_ext, tgt)
                    if out:
                        results[cname][bucket].append(out)
                        taken.add(cname)

            rec("All_1.5R", entry + side * 1.5 * rk)
            rec("All_2.0R", entry + side * 2.0 * rk)
            if vw_ok:
                rec("All_VWAP", vw)
            if kz:
                rec("KZ_1.5R", entry + side * 1.5 * rk)
                rec("KZ_2.0R", entry + side * 2.0 * rk)
            if delta_ok:
                rec("Delta_All_2.0R", entry + side * 2.0 * rk)
            if kz and delta_ok:
                rec("Delta_KZ_1.5R", entry + side * 1.5 * rk)
                rec("Delta_KZ_2.0R", entry + side * 2.0 * rk)
            break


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

    tags = ["All_1.5R", "All_2.0R", "All_VWAP", "KZ_1.5R", "KZ_2.0R", "Delta_All_2.0R", "Delta_KZ_1.5R", "Delta_KZ_2.0R"]
    configs = [f"{p}_{t}" for p in ("FVG1m", "FVG5m") for t in tags]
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

            d_hi = hi[ds:de]; d_lo = lo[ds:de]; d_cl = cl[ds:de]; d_op = op[ds:de]; d_vol = vol[ds:de]; d_mins = mins[ds:de]
            tp = (d_hi + d_lo + d_cl) / 3.0
            cv = np.cumsum(d_vol)
            vwap1 = np.divide(np.cumsum(tp * d_vol), cv, out=d_cl.copy(), where=cv > 0)

            orb_mask = (d_mins >= 555) & (d_mins < 570)
            orb_h = float(np.max(d_hi[orb_mask])) if np.any(orb_mask) else 0.0
            orb_l = float(np.min(d_lo[orb_mask])) if np.any(orb_mask) else 0.0

            # 1m FVG
            run_tf_fvg(d_hi, d_lo, d_cl, d_op, d_vol, d_mins, vwap1, pdh, pdl, orb_h, orb_l, bucket, results, "FVG1m", max_retest=8)

            # 5m FVG (bucket 1m into 5m)
            b5_m, b5_o, b5_h, b5_l, b5_c, b5_v = [], [], [], [], [], []
            cur_b = -1
            for k in range(len(d_mins)):
                m = int(d_mins[k])
                if m < 555 or m > 925:
                    continue
                bm = m - (m % 5)
                if bm != cur_b:
                    if cur_b != -1:
                        b5_m.append(cur_b); b5_o.append(co); b5_h.append(ch); b5_l.append(cl_); b5_c.append(cc); b5_v.append(cv5)
                    cur_b = bm
                    co, ch, cl_, cc, cv5 = d_op[k], d_hi[k], d_lo[k], d_cl[k], d_vol[k]
                else:
                    if d_hi[k] > ch: ch = d_hi[k]
                    if d_lo[k] < cl_: cl_ = d_lo[k]
                    cc = d_cl[k]; cv5 += d_vol[k]
            if cur_b != -1:
                b5_m.append(cur_b); b5_o.append(co); b5_h.append(ch); b5_l.append(cl_); b5_c.append(cc); b5_v.append(cv5)
            if len(b5_c) >= 15:
                m5 = np.array(b5_m, dtype=np.int32)
                o5 = np.array(b5_o, dtype=np.float64); h5 = np.array(b5_h, dtype=np.float64)
                l5 = np.array(b5_l, dtype=np.float64); c5 = np.array(b5_c, dtype=np.float64)
                v5 = np.array(b5_v, dtype=np.float64)
                tp5 = (h5 + l5 + c5) / 3.0
                cv5a = np.cumsum(v5)
                vwap5 = np.divide(np.cumsum(tp5 * v5), cv5a, out=c5.copy(), where=cv5a > 0)
                run_tf_fvg(h5, l5, c5, o5, v5, m5, vwap5, pdh, pdl, orb_h, orb_l, bucket, results, "FVG5m", max_retest=5)

        if (idx_f + 1) % 200 == 0:
            print(f"Processed {idx_f + 1}/{len(avail_files)} stocks...", flush=True)

    summary = {
        "stocks_tested": len(avail_files),
        "total_days": len(sorted_dates),
        "split_date_oos": split_date,
        "friction_pct": round(FRICTION_PCT * 100, 3),
        "strategies": {},
    }
    print("\n=== LIQUIDITY SWEEP + FVG + VWAP BACKTEST (MIS 0.06% Friction) ===")
    for cname in configs:
        s_is = summarize(results[cname]["is"], is_days)
        s_oos = summarize(results[cname]["oos"], oos_days)
        summary["strategies"][cname] = {"in_sample": s_is, "out_of_sample": s_oos}
        print(
            f"{cname:22s} | IS: n={s_is.get('n',0):5d} WR={s_is.get('wr_pct',0):5.1f}% PF={s_is.get('pf',0):5.2f} E(R)={s_is.get('e_r',0):+6.3f} "
            f"| OOS: n={s_oos.get('n',0):5d} WR={s_oos.get('wr_pct',0):5.1f}% PF={s_oos.get('pf',0):5.2f} E(R)={s_oos.get('e_r',0):+6.3f}"
        )

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
