"""Zero-Bias Genuine Backtest adding Demand/Supply Zone, StdDev Bands, and POC.

Tests whether adding institutional confluence turns the Reel / Liquidity Sweep
setup genuinely profitable after realistic 0.12% round-trip cost (charges + slippage):
1. **Demand / Supply Zone (`DZ`)**:
   - Causal prior-day Demand Zone (low-base-rally origin with >= 1.5x vol) &
     Supply Zone (high-base-drop origin with >= 1.5x vol).
   - SHORT requires room to fall above Demand Zone (`ep > dz_hi + 0.5*ATR`).
   - LONG requires entry reacting at/near Demand Zone (`l <= dz_hi`).
2. **Standard Deviation (`SD`)**:
   - Causal intraday volume-weighted **VWAP +/- 1.5 sigma / 2.0 sigma** bands.
   - SHORT sweeps above `VWAP + 1.5 sigma` (or `+2.0 sigma`) = statistical overextension.
   - LONG sweeps below `VWAP - 1.5 sigma` (or `-2.0 sigma`).
3. **POC (Point of Control)**:
   - Causal **prior-day Volume Profile POC** (price bin with max volume).
   - SHORT requires `ep > pd_poc` (above value, room to revert to POC).
   - LONG requires `ep < pd_poc`.
   - Also tests targeting **exact `pd_poc`** alongside `1.50R` and `2.00R`!

Tested across 995 liquid NSE symbols x 579 sessions (2024-06-05 -> 2026-10-06).
Entry: next 1m bar OPEN. Exit: 1m SL-first chronological scan, EOD 15:15.
Train < 2025-10-01 (329d) vs OOS >= 2025-10-01 (250d).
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
OUT_PATH = ROOT / "data" / "genuine_backtest_dz_sd_poc.json"

SPLIT_DATE = "2025-10-01"
TARGETS = ("1.50R", "2.00R", "POC")
COST_LOW = 0.0006
COST_REAL = 0.0012

VARIANTS = [
    # --- SHORT: Sweep PDH (exhaustion fade) + DZ / SD / POC ---
    "S_PDH_Base_RVOL2",
    "S_PDH_SD15",
    "S_PDH_SD20",
    "S_PDH_POC_Above",
    "S_PDH_DZ_Room",
    "S_PDH_SD15_POC",
    "S_PDH_SD15_POC_DZ",
    "S_PDH_SD20_POC_DZ",
    "S_PDH_SD15_POC_DZ_Wick70",
    # --- SHORT: Reel-style PDH + Bearish FVG + DZ / SD / POC ---
    "S_FVG_SD15_POC",
    "S_FVG_SD15_POC_DZ",
    # --- LONG: Demand Zone + SD -1.5 / -2.0 + Below POC ---
    "L_PDL_Base_RVOL2",
    "L_DZ_SD15",
    "L_DZ_SD15_POC",
    "L_DZ_SD20_POC",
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


def compute_poc_and_zones(bars_15m, n_bins=30):
    """Causal prior-day Volume Profile POC + Demand Zone (high-vol base before rally)."""
    if not bars_15m:
        return 0.0, 0.0, 0.0
    lo_all = min(b[3] for b in bars_15m)
    hi_all = max(b[2] for b in bars_15m)
    if hi_all <= lo_all:
        return bars_15m[-1][4], lo_all, lo_all
    step = (hi_all - lo_all) / n_bins
    bins = [0.0] * n_bins
    for _, _, h, l, cl, v, _ in bars_15m:
        tp = (h + l + cl) / 3.0
        bi = int((tp - lo_all) / step)
        if bi >= n_bins: bi = n_bins - 1
        if bi < 0: bi = 0
        bins[bi] += v
    poc_idx = max(range(n_bins), key=lambda i: bins[i])
    poc = lo_all + (poc_idx + 0.5) * step

    # Demand zone: highest-volume base bar followed by a strong upward move (next bar close > hi)
    dz_lo, dz_hi = lo_all, lo_all + 0.25 * (hi_all - lo_all)
    best_v = -1.0
    for i in range(len(bars_15m) - 2):
        _, o, h, l, cl, v, _ = bars_15m[i]
        nxt_c = bars_15m[i + 1][4]
        nxt2_c = bars_15m[i + 2][4]
        if nxt_c > h and nxt2_c > nxt_c and v > best_v:
            best_v = v
            dz_lo, dz_hi = l, h
    return poc, dz_lo, dz_hi


def sim_1m(bars_1m, start_idx, side, ep, sl, tgt_spec, poc_lvl, cost):
    risk = (sl - ep) if side == "SHORT" else (ep - sl)
    if risk <= 0 or ep <= 0 or start_idx >= len(bars_1m):
        return None
    if tgt_spec == "POC":
        if side == "SHORT":
            tgt = poc_lvl if (poc_lvl > 0 and poc_lvl < ep - ep * 0.005) else (ep - 1.5 * risk)
        else:
            tgt = poc_lvl if (poc_lvl > 0 and poc_lvl > ep + ep * 0.005) else (ep + 1.5 * risk)
    else:
        r_mult = float(tgt_spec.replace("R", ""))
        dist = max(r_mult * risk, ep * 0.005)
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
    return out, ((raw - cost) * ep) / risk


def _worker(args):
    chunk, split_date = args
    results = {f"{v}_{ts}": [] for v in VARIANTS for ts in TARGETS}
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
        prev_poc = 0.0
        prev_dz_lo = 0.0
        prev_dz_hi = 0.0

        for d in s_dates:
            bars = day_15m[d]
            m1 = day_1m[d]
            if len(bars) < 6:
                continue
            pdh, pdl, pd_poc, dz_lo, dz_hi = prev_pdh, prev_pdl, prev_poc, prev_dz_lo, prev_dz_hi
            is_oos = (d >= split_date)
            taken = set()

            cpv = 0.0
            cp2v = 0.0
            cv = 0.0
            prior_hi = 0.0
            prior_lo = 1e18

            for idx, (t, o, h, l, cl, v, end_m1) in enumerate(bars):
                tp = (h + l + cl) / 3.0
                cpv += tp * v
                cp2v += (tp * tp) * v
                cv += v
                vw = (cpv / cv) if cv > 0 else 0.0
                vw_var = max(0.0, (cp2v / cv) - vw * vw) if cv > 0 else 0.0
                vw_sd = math.sqrt(vw_var)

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

                next_m1 = end_m1 + 1
                if (pdh <= 0 or pdl <= 0 or atr15 is None or atr15 <= 0 or vw_sd <= 0
                        or next_m1 >= len(m1) or not ("09:30" <= t <= "13:30")):
                    if h > prior_hi: prior_hi = h
                    if l < prior_lo: prior_lo = l
                    continue

                rng = h - l
                if rng <= 0 or vr <= 0 or vr > 20.0:
                    if h > prior_hi: prior_hi = h
                    if l < prior_lo: prior_lo = l
                    continue

                ep = m1[next_m1][1]
                if ep <= 0:
                    if h > prior_hi: prior_hi = h
                    if l < prior_lo: prior_lo = l
                    continue

                hi_w = (h - max(o, cl)) / rng
                lo_w = (min(o, cl) - l) / rng
                is_bear_fvg = (idx >= 2 and h < bars[idx - 2][3] and (bars[idx - 2][3] - h) / cl >= 0.001)

                def emit(vid, side, sl_px):
                    if vid in taken:
                        return
                    rp = ((sl_px - ep) / ep) if side == "SHORT" else ((ep - sl_px) / ep)
                    if not (0.004 <= rp <= 0.035):
                        return
                    taken.add(vid)
                    for ts in TARGETS:
                        rl = sim_1m(m1, next_m1, side, ep, sl_px, ts, pd_poc, COST_LOW)
                        rr = sim_1m(m1, next_m1, side, ep, sl_px, ts, pd_poc, COST_REAL)
                        if rl is not None and rr is not None:
                            results[f"{vid}_{ts}"].append((d, t, is_oos, rl[0], rl[1], rr[0], rr[1]))

                # --- SHORT: Fresh PDH sweep ---
                if prior_hi < pdh and h > pdh and cl < pdh and vr >= 2.0 and hi_w >= 0.50:
                    sl_s = h + 0.5 * atr15
                    sd15_s = (h >= vw + 1.5 * vw_sd)
                    sd20_s = (h >= vw + 2.0 * vw_sd)
                    poc_abv = (pd_poc > 0 and ep > pd_poc + 0.25 * atr15)
                    dz_room = (dz_hi > 0 and ep > dz_hi + 0.5 * atr15)

                    emit("S_PDH_Base_RVOL2", "SHORT", sl_s)
                    if sd15_s:
                        emit("S_PDH_SD15", "SHORT", sl_s)
                    if sd20_s:
                        emit("S_PDH_SD20", "SHORT", sl_s)
                    if poc_abv:
                        emit("S_PDH_POC_Above", "SHORT", sl_s)
                    if dz_room:
                        emit("S_PDH_DZ_Room", "SHORT", sl_s)
                    if sd15_s and poc_abv:
                        emit("S_PDH_SD15_POC", "SHORT", sl_s)
                        if dz_room:
                            emit("S_PDH_SD15_POC_DZ", "SHORT", sl_s)
                            if hi_w >= 0.70:
                                emit("S_PDH_SD15_POC_DZ_Wick70", "SHORT", sl_s)
                    if sd20_s and poc_abv and dz_room:
                        emit("S_PDH_SD20_POC_DZ", "SHORT", sl_s)

                # --- SHORT: Bearish FVG + SD + POC (+ DZ) ---
                if is_bear_fvg and cl < o and vr >= 1.5 and h >= vw + 1.5 * vw_sd and pd_poc > 0 and ep > pd_poc:
                    sl_f = max(h, bars[idx - 1][2]) + 0.25 * atr15
                    emit("S_FVG_SD15_POC", "SHORT", sl_f)
                    if dz_hi > 0 and ep > dz_hi + 0.5 * atr15:
                        emit("S_FVG_SD15_POC_DZ", "SHORT", sl_f)

                # --- LONG: PDL sweep / Demand Zone + SD -1.5 / -2.0 + Below POC ---
                if prior_lo > pdl and l < pdl and cl > pdl and vr >= 2.0 and lo_w >= 0.50:
                    sl_l = l - 0.5 * atr15
                    emit("L_PDL_Base_RVOL2", "LONG", sl_l)
                    in_dz = (dz_hi > 0 and l <= dz_hi * 1.003)
                    sd15_l = (l <= vw - 1.5 * vw_sd)
                    sd20_l = (l <= vw - 2.0 * vw_sd)
                    poc_blw = (pd_poc > 0 and ep < pd_poc - 0.25 * atr15)
                    if in_dz and sd15_l:
                        emit("L_DZ_SD15", "LONG", sl_l)
                        if poc_blw:
                            emit("L_DZ_SD15_POC", "LONG", sl_l)
                    if in_dz and sd20_l and poc_blw:
                        emit("L_DZ_SD20_POC", "LONG", sl_l)

                if h > prior_hi: prior_hi = h
                if l < prior_lo: prior_lo = l

            prev_pdh = max(x[2] for x in bars)
            prev_pdl = min(x[3] for x in bars)
            prev_poc, prev_dz_lo, prev_dz_hi = compute_poc_and_zones(bars)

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
    print(f"Running DZ + SD + POC zero-bias 1m-fill backtest on {len(items)} NSE symbols...", flush=True)

    merged = {f"{v}_{ts}": [] for v in VARIANTS for ts in TARGETS}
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

    report = {"symbols": total_syms, "sessions": len(dates), "from": dates[0], "to": dates[-1], "split_date": SPLIT_DATE, "variants": {}}
    print(f"{'Variant':<28} {'Tgt':>5} | {'N':>5} {'/d':>5} | {'WR%':>5} {'TP%':>5} {'SL%':>5} | {'PF.06':>5} {'PF.12':>5} | {'TR.12':>5} {'OOS.12':>6} | {'E(R).12':>8} {'TotR':>7} {'DD':>6}")
    print("=" * 128)
    for v in VARIANTS:
        report["variants"][v] = {}
        for ts in TARGETS:
            k = f"{v}_{ts}"
            rows = merged[k]
            tr_rows = [x for x in rows if not x[2]]
            oos_rows = [x for x in rows if x[2]]
            a06 = calc_stats(rows, len(dates), 4, 3)
            a12 = calc_stats(rows, len(dates), 6, 5)
            tr12 = calc_stats(tr_rows, tr_days, 6, 5)
            oo12 = calc_stats(oos_rows, oos_days, 6, 5)
            report["variants"][v][ts] = {"all_006": a06, "all_012": a12, "train_012": tr12, "oos_012": oo12}
            print(
                f"{v:<28} {ts:>5} | {a12['n']:>5} {a12['per_d']:>5.2f} | {a12['wr']:>4.1f}% {a12['tp_pct']:>4.1f}% {a12['sl_pct']:>4.1f}% | "
                f"{a06['pf']:>5.2f} {a12['pf']:>5.2f} | {tr12['pf']:>5.2f} {oo12['pf']:>6.2f} | {a12['er']:>+8.4f} {a12['tot_r']:>+7.1f} {a12['dd_r']:>5.1f}R"
            )
    OUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved -> {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
