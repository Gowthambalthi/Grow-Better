"""Zero-Bias Genuine Backtest of ALL 9 ICT / Smart Money Models (1-Minute Fills).

Tests every ICT card shown on `public/strategy-history.html`:
1. `ict_bsl_mss_fvg_s`   — Sweep above PDH (BSL) -> Bearish MSS -> Bearish FVG retest (SHORT)
2. `ict_bsl_mss_ote_s`   — Sweep above PDH (BSL) -> Bearish MSS -> 0.62-0.79 OTE retrace (SHORT)
3. `ict_orb15_fvg_rv3_s` — 15m ORB High sweep w/ RVOL >= 3.0 -> Bearish FVG retest (SHORT)
4. `ict_silver_bullet_s` — 10:00-11:00 IST window, PDH sweep + Bearish FVG retest (SHORT)
5. `ict_ssl_mss_fvg_l`   — Sweep below PDL (SSL) -> Bullish MSS -> Bullish FVG retest (LONG)
6. `ict_ssl_mss_ote_l`   — Sweep below PDL (SSL) -> Bullish MSS -> 0.62-0.79 OTE retrace (LONG)
7. `ict_sweep_bpr`       — PDH/PDL sweep + overlapping Bull/Bear FVG (BPR) retest (SHORT & LONG)
8. `ict_smt_mss_ob_bb`   — Sweep + MSS + Breaker Block (prior opposing candle) retest (SHORT & LONG)
9. `ict_cisd_ifvg`       — Sweep + Change in State of Delivery + Inverted FVG retest (SHORT & LONG)

Unified zero-bias rules:
- Full 995 liquid NSE symbols (`data/universe_filtered.json`)
- Full 579 sessions (`data/ohlcv_1m_full/*.json`, 2024-06-05 -> 2026-10-06)
- Causal 15m structure signals; entry at **next 1-minute bar OPEN**
- SL/TP checked chronologically on **1-minute bars** (SL-first when ambiguous) through 15:15 EOD
- Dual friction: `0.06%` (charges only) and `0.12%` (charges + slippage)
- Train `< 2025-10-01` (329d) vs OOS Holdout `>= 2025-10-01` (250d)
- Target: 1.50R & 2.00R (standard ICT R:R)
"""

import json
import math
import os
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import orjson

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
DIR_1M = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "genuine_backtest_all_ict.json"

SPLIT_DATE = "2025-10-01"
TARGETS = (1.50, 2.00)
COST_LOW = 0.0006
COST_REAL = 0.0012

MODELS = [
    "ict_bsl_mss_fvg_s",
    "ict_bsl_mss_ote_s",
    "ict_orb15_fvg_rv3_s",
    "ict_silver_bullet_s",
    "ict_ssl_mss_fvg_l",
    "ict_ssl_mss_ote_l",
    "ict_sweep_bpr_s",
    "ict_sweep_bpr_l",
    "ict_smt_mss_bb_s",
    "ict_smt_mss_bb_l",
    "ict_cisd_ifvg_s",
    "ict_cisd_ifvg_l",
]


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n == 0:
        return [0.0, 0.0]
    p = wins / n
    d = 1.0 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / d
    return [round(max(0.0, c - h) * 100.0, 1), round(min(1.0, c + h) * 100.0, 1)]


def mean_ci(vals, z: float = 1.96):
    n = len(vals)
    if n == 0:
        return (0.0, [0.0, 0.0])
    m = sum(vals) / n
    if n < 2:
        return (round(m, 4), [round(m, 4), round(m, 4)])
    var = sum((x - m) ** 2 for x in vals) / (n - 1)
    se = math.sqrt(var / n)
    return (round(m, 4), [round(m - z * se, 4), round(m + z * se, 4)])


def sim_1m(bars_1m, start_idx, side, ep, sl, r_tgt, cost):
    risk = (sl - ep) if side == "SHORT" else (ep - sl)
    if risk <= 0 or ep <= 0 or start_idx >= len(bars_1m):
        return None
    dist = max(r_tgt * risk, ep * 0.006)
    tgt = (ep - dist) if side == "SHORT" else (ep + dist)
    ex_px = bars_1m[-1][4]
    out = "EOD"
    for j in range(start_idx, len(bars_1m)):
        tm, _, h, l, c = bars_1m[j]
        if side == "SHORT":
            if h >= sl:
                ex_px = sl; out = "SL"; break
            if l <= tgt:
                ex_px = tgt; out = "TP"; break
        else:
            if l <= sl:
                ex_px = sl; out = "SL"; break
            if h >= tgt:
                ex_px = tgt; out = "TP"; break
        if tm >= "15:15":
            ex_px = c; out = "EOD"; break
    raw = ((ep - ex_px) / ep) if side == "SHORT" else ((ex_px - ep) / ep)
    net_ret = raw - cost
    return out, (net_ret * ep) / risk


def _worker(args):
    chunk, split_date = args
    results = {f"{m}_{rt:.2f}R": [] for m in MODELS for rt in TARGETS}
    dates_seen = set()
    syms_ok = 0

    for sym in chunk:
        fp = DIR_1M / f"{sym}.json"
        if not fp.exists():
            continue
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles") or raw
        except Exception:
            continue
        if len(candles) < 500:
            continue

        day_1m = {}
        cur_buckets = {}
        for c in candles:
            ts = str(c[0])
            if len(ts) < 16:
                continue
            d, tm = ts[:10], ts[11:16]
            if not ("09:15" <= tm <= "15:29"):
                continue
            o, h, l, cl = float(c[1]), float(c[2]), float(c[3]), float(c[4])
            v = float(c[5] or 0.0)
            arr = day_1m.setdefault(d, [])
            m_idx = len(arr)
            arr.append((tm, o, h, l, cl))

            hh, mm = int(tm[:2]), int(tm[3:5])
            m0 = hh * 60 + mm
            b0 = m0 - ((m0 - 555) % 15)
            key = (d, b0)
            st = cur_buckets.get(key)
            if st is None:
                cur_buckets[key] = [d, f"{b0 // 60:02d}:{b0 % 60:02d}", o, h, l, cl, v, m_idx]
            else:
                if h > st[3]: st[3] = h
                if l < st[4]: st[4] = l
                st[5] = cl
                st[6] += v
                st[7] = m_idx

        if not day_1m:
            continue
        syms_ok += 1

        day_15m = {}
        for key in sorted(cur_buckets.keys()):
            d, t, o, h, l, cl, v, end_idx = cur_buckets[key]
            day_15m.setdefault(d, []).append((t, o, h, l, cl, v, end_idx))

        s_dates = sorted(day_15m.keys())
        for d in s_dates:
            dates_seen.add(d)

        vol_buf = []
        tr_buf = []
        atr15 = None
        prev_c = None
        prev_pdh = 0.0
        prev_pdl = 0.0

        for di, d in enumerate(s_dates):
            bars = day_15m[d]
            m1 = day_1m[d]
            if len(bars) < 8:
                continue
            pdh, pdl = prev_pdh, prev_pdl
            orb_hi = bars[0][2] if bars[0][0] == "09:15" else 0.0
            is_oos = (d >= split_date)
            taken = set()

            # Rolling causal intra-day state
            bsl_swept = False
            bsl_hi = 0.0
            bsl_lo_before = 1e18
            bsl_bar = -1
            ssl_swept = False
            ssl_lo = 1e18
            ssl_hi_before = 0.0
            ssl_bar = -1
            orb_swept = False
            orb_sw_hi = 0.0
            orb_sw_bar = -1
            bull_fvg = None  # (lo, hi, bar_idx)
            bear_fvg = None  # (lo, hi, bar_idx)
            mss_bear = None  # (sw_hi, mss_lo, bar_idx, bb_lvl)
            mss_bull = None  # (sw_lo, mss_hi, bar_idx, bb_lvl)
            last_bull_open = 0.0
            last_bear_open = 0.0
            sb_done = False

            for idx, (t, o, h, l, cl, v, end_m1) in enumerate(bars):
                tr = (h - l) if prev_c is None else max(h - l, abs(h - prev_c), abs(l - prev_c))
                if atr15 is None:
                    tr_buf.append(tr)
                    if len(tr_buf) == 14:
                        atr15 = sum(tr_buf) / 14.0
                else:
                    atr15 = (atr15 * 13.0 + tr) / 14.0
                prev_c = cl

                v20 = (sum(vol_buf[-20:]) / 20.0) if len(vol_buf) >= 20 else 0.0
                vol_buf.append(v)
                vr = (v / v20) if v20 > 0 else 0.0

                if cl > o:
                    last_bull_open = o
                elif cl < o:
                    last_bear_open = o

                # Detect 3-bar FVG causally at bar idx
                new_bull_fvg = None
                new_bear_fvg = None
                if idx >= 2:
                    _, _, h2, l2, _, _, _ = bars[idx - 2]
                    if l > h2:
                        new_bull_fvg = (h2, l, idx)
                        bull_fvg = new_bull_fvg
                    if h < l2:
                        new_bear_fvg = (h, l2, idx)
                        bear_fvg = new_bear_fvg

                next_m1 = end_m1 + 1
                if pdh <= 0 or pdl <= 0 or atr15 is None or atr15 <= 0 or next_m1 >= len(m1):
                    continue

                # Track fresh BSL (PDH) & SSL (PDL) sweeps
                if not bsl_swept and h > pdh and cl < pdh and t <= "13:30":
                    bsl_swept = True
                    bsl_hi = h
                    bsl_lo_before = min(b[3] for b in bars[max(0, idx - 3):idx + 1])
                    bsl_bar = idx
                if not ssl_swept and l < pdl and cl > pdl and t <= "13:30":
                    ssl_swept = True
                    ssl_lo = l
                    ssl_hi_before = max(b[2] for b in bars[max(0, idx - 3):idx + 1])
                    ssl_bar = idx
                if not orb_swept and orb_hi > 0 and idx >= 1 and h > orb_hi and cl < orb_hi and vr >= 3.0 and t <= "12:00":
                    orb_swept = True
                    orb_sw_hi = h
                    orb_sw_bar = idx

                # Detect Bearish MSS after BSL sweep (close below local swing low)
                if bsl_swept and mss_bear is None and idx > bsl_bar and idx - bsl_bar <= 6 and cl < bsl_lo_before and cl < o:
                    mss_bear = (bsl_hi, l, idx, last_bull_open or o)
                # Detect Bullish MSS after SSL sweep (close above local swing high)
                if ssl_swept and mss_bull is None and idx > ssl_bar and idx - ssl_bar <= 6 and cl > ssl_hi_before and cl > o:
                    mss_bull = (ssl_lo, h, idx, last_bear_open or o)

                if not ("09:30" <= t <= "14:30"):
                    continue
                ep = m1[next_m1][1]
                if ep <= 0:
                    continue

                def try_emit(mid, side, sl_px):
                    if mid in taken:
                        return
                    rp = ((sl_px - ep) / ep) if side == "SHORT" else ((ep - sl_px) / ep)
                    if not (0.004 <= rp <= 0.035):
                        return
                    taken.add(mid)
                    for rt in TARGETS:
                        rl = sim_1m(m1, next_m1, side, ep, sl_px, rt, COST_LOW)
                        rr = sim_1m(m1, next_m1, side, ep, sl_px, rt, COST_REAL)
                        if rl is not None and rr is not None:
                            results[f"{mid}_{rt:.2f}R"].append((d, t, is_oos, rl[0], rl[1], rr[0], rr[1]))

                # 1. ict_bsl_mss_fvg_s
                if mss_bear and bear_fvg and bear_fvg[2] >= mss_bear[2] and idx > bear_fvg[2] and idx - bear_fvg[2] <= 6:
                    f_lo, f_hi, _ = bear_fvg
                    if h >= f_lo and cl <= f_hi:
                        try_emit("ict_bsl_mss_fvg_s", "SHORT", mss_bear[0] + 0.25 * atr15)

                # 2. ict_bsl_mss_ote_s (0.62 - 0.79 retracement)
                if mss_bear and idx > mss_bear[2] and idx - mss_bear[2] <= 8:
                    rng = mss_bear[0] - mss_bear[1]
                    if rng > 0.3 * atr15:
                        ote_lo = mss_bear[1] + 0.62 * rng
                        ote_hi = mss_bear[1] + 0.79 * rng
                        if h >= ote_lo and l <= ote_hi and cl < o:
                            try_emit("ict_bsl_mss_ote_s", "SHORT", mss_bear[0] + 0.25 * atr15)

                # 3. ict_orb15_fvg_rv3_s
                if orb_swept and bear_fvg and bear_fvg[2] >= orb_sw_bar and idx > bear_fvg[2] and idx - bear_fvg[2] <= 6:
                    f_lo, f_hi, _ = bear_fvg
                    if h >= f_lo and cl <= f_hi:
                        try_emit("ict_orb15_fvg_rv3_s", "SHORT", orb_sw_hi + 0.25 * atr15)

                # 4. ict_silver_bullet_s (10:00 - 11:00 IST window)
                if not sb_done and "10:00" <= t <= "11:00" and bsl_swept and bear_fvg and idx >= bear_fvg[2] and h >= bear_fvg[0] and cl < bear_fvg[1]:
                    sb_done = True
                    try_emit("ict_silver_bullet_s", "SHORT", bsl_hi + 0.25 * atr15)

                # 5. ict_ssl_mss_fvg_l
                if mss_bull and bull_fvg and bull_fvg[2] >= mss_bull[2] and idx > bull_fvg[2] and idx - bull_fvg[2] <= 6:
                    f_lo, f_hi, _ = bull_fvg
                    if l <= f_hi and cl >= f_lo:
                        try_emit("ict_ssl_mss_fvg_l", "LONG", mss_bull[0] - 0.25 * atr15)

                # 6. ict_ssl_mss_ote_l
                if mss_bull and idx > mss_bull[2] and idx - mss_bull[2] <= 8:
                    rng = mss_bull[1] - mss_bull[0]
                    if rng > 0.3 * atr15:
                        ote_hi = mss_bull[1] - 0.62 * rng
                        ote_lo = mss_bull[1] - 0.79 * rng
                        if l <= ote_hi and h >= ote_lo and cl > o:
                            try_emit("ict_ssl_mss_ote_l", "LONG", mss_bull[0] - 0.25 * atr15)

                # 7. ict_sweep_bpr (overlapping bull & bear FVG after sweep)
                if bull_fvg and bear_fvg and abs(bull_fvg[2] - bear_fvg[2]) <= 4:
                    ov_lo = max(bull_fvg[0], bear_fvg[0])
                    ov_hi = min(bull_fvg[1], bear_fvg[1])
                    if ov_hi > ov_lo:
                        if bsl_swept and h >= ov_lo and cl < ov_hi and cl < o:
                            try_emit("ict_sweep_bpr_s", "SHORT", bsl_hi + 0.25 * atr15)
                        if ssl_swept and l <= ov_hi and cl > ov_lo and cl > o:
                            try_emit("ict_sweep_bpr_l", "LONG", ssl_lo - 0.25 * atr15)

                # 8. ict_smt_mss_bb (Breaker Block retest after sweep + MSS)
                if mss_bear and idx > mss_bear[2] and idx - mss_bear[2] <= 8:
                    bb = mss_bear[3]
                    if bb > 0 and h >= bb and cl < bb and cl < o:
                        try_emit("ict_smt_mss_bb_s", "SHORT", mss_bear[0] + 0.25 * atr15)
                if mss_bull and idx > mss_bull[2] and idx - mss_bull[2] <= 8:
                    bb = mss_bull[3]
                    if bb > 0 and l <= bb and cl > bb and cl > o:
                        try_emit("ict_smt_mss_bb_l", "LONG", mss_bull[0] - 0.25 * atr15)

                # 9. ict_cisd_ifvg (Change in State of Delivery + Inverted FVG)
                if bsl_swept and bull_fvg and bull_fvg[2] <= bsl_bar and idx > bsl_bar and idx - bsl_bar <= 6 and cl < bull_fvg[0] and cl < last_bull_open:
                    try_emit("ict_cisd_ifvg_s", "SHORT", bsl_hi + 0.25 * atr15)
                if ssl_swept and bear_fvg and bear_fvg[2] <= ssl_bar and idx > ssl_bar and idx - ssl_bar <= 6 and cl > bear_fvg[1] and cl > last_bear_open:
                    try_emit("ict_cisd_ifvg_l", "LONG", ssl_lo - 0.25 * atr15)

            prev_pdh = max(x[2] for x in bars)
            prev_pdl = min(x[3] for x in bars)

    return syms_ok, sorted(dates_seen), results


def calc_stats(rows, sessions, r_idx, out_idx):
    n = len(rows)
    if n == 0:
        return {"n": 0, "per_d": 0.0, "wr": 0.0, "wr_ci": [0, 0], "tp_pct": 0.0, "sl_pct": 0.0, "pf": 0.0, "er": 0.0, "er_ci": [0, 0], "tot_r": 0.0, "dd_r": 0.0}
    rs = [x[r_idx] for x in rows]
    outs = [x[out_idx] for x in rows]
    wins = sum(1 for r in rs if r > 0)
    gp = sum(r for r in rs if r > 0)
    gl = abs(sum(r for r in rs if r <= 0))
    er, er_ci = mean_ci(rs)
    eq = peak = dd = 0.0
    for x in sorted(rows, key=lambda z: (z[0], z[1])):
        eq += x[r_idx]
        if eq > peak: peak = eq
        if peak - eq > dd: dd = peak - eq
    return {
        "n": n,
        "per_d": round(n / max(1, sessions), 2),
        "wr": round(wins / n * 100.0, 1),
        "wr_ci": wilson_ci(wins, n),
        "tp_pct": round(outs.count("TP") / n * 100.0, 1),
        "sl_pct": round(outs.count("SL") / n * 100.0, 1),
        "pf": round(gp / gl, 2) if gl > 0 else 99.0,
        "er": er,
        "er_ci": er_ci,
        "tot_r": round(sum(rs), 2),
        "dd_r": round(dd, 2),
    }


def main():
    uni_raw = orjson.loads(UNIVERSE_PATH.read_bytes())
    uni = uni_raw.get("stocks") or [] if isinstance(uni_raw, dict) else uni_raw
    symbols = [u["symbol"] if isinstance(u, dict) else str(u) for u in uni]
    items = [s for s in symbols if (DIR_1M / f"{s}.json").exists()]
    nw = max(2, min(8, os.cpu_count() or 4))
    chunks = [items[i::nw] for i in range(nw)]
    print(f"Running ZERO-BIAS 1m-fill backtest for ALL 9 ICT/SMC models on {len(items)} NSE symbols...", flush=True)

    merged = {f"{m}_{rt:.2f}R": [] for m in MODELS for rt in TARGETS}
    all_dates = set()
    total_syms = 0
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for syms_ok, d_list, part in ex.map(_worker, [(ch, SPLIT_DATE) for ch in chunks]):
            total_syms += syms_ok
            all_dates.update(d_list)
            for k, v in part.items():
                merged[k].extend(v)

    dates = sorted(all_dates)
    tr_days = sum(1 for d in dates if d < SPLIT_DATE)
    oos_days = sum(1 for d in dates if d >= SPLIT_DATE)
    print(f"Done! {total_syms} symbols | {len(dates)} sessions ({dates[0]} -> {dates[-1]}) | Train={tr_days}d | OOS={oos_days}d\n", flush=True)

    report = {"symbols": total_syms, "sessions": len(dates), "from": dates[0], "to": dates[-1], "split_date": SPLIT_DATE, "models": {}}
    print(f"{'Model':<24} {'Tgt':>5} | {'N':>5} {'/d':>5} | {'WR%':>5} {'TP%':>5} {'SL%':>5} | {'PF.06':>5} {'PF.12':>5} | {'TR.12':>5} {'OOS.12':>6} | {'E(R).12':>8} {'TotR':>7} {'DD':>6}")
    print("=" * 124)
    for m in MODELS:
        report["models"][m] = {}
        for rt in TARGETS:
            k = f"{m}_{rt:.2f}R"
            rows = merged[k]
            tr_rows = [x for x in rows if not x[2]]
            oos_rows = [x for x in rows if x[2]]
            a06 = calc_stats(rows, len(dates), 4, 3)
            a12 = calc_stats(rows, len(dates), 6, 5)
            tr12 = calc_stats(tr_rows, tr_days, 6, 5)
            oo12 = calc_stats(oos_rows, oos_days, 6, 5)
            report["models"][m][f"{rt:.2f}R"] = {"all_006": a06, "all_012": a12, "train_012": tr12, "oos_012": oo12}
            print(
                f"{m:<24} {rt:>4.2f}R | {a12['n']:>5} {a12['per_d']:>5.2f} | {a12['wr']:>4.1f}% {a12['tp_pct']:>4.1f}% {a12['sl_pct']:>4.1f}% | "
                f"{a06['pf']:>5.2f} {a12['pf']:>5.2f} | {tr12['pf']:>5.2f} {oo12['pf']:>6.2f} | {a12['er']:>+8.4f} {a12['tot_r']:>+7.1f} {a12['dd_r']:>5.1f}R"
            )
    OUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved -> {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
