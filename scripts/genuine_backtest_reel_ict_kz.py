"""Zero-Bias Genuine Backtest of the Instagram Reel Strategy (@mr._futures / DhN4u16ARJ4).

Exact strategy extracted from the Reel (ICT Killzones + Pivots [TFO]):
- Time window: Morning Killzone (09:30 - 11:00 IST, NSE equivalent of NYAM session).
- Sweep: Price sweeps above a prior session key high (NSE equivalents of LNDN/ASIA High:
  15m ORB High, PDH, or Prior-Day Afternoon High 13:00-15:15) and rejects downward.
- Trigger: 3-bar Bearish Fair Value Gap (FVG: bar[i-2].low > bar[i].high).
  - Direct entry: next 1m bar OPEN immediately after the FVG displacement candle closes.
  - Retest entry: wait for price to retrace into the FVG and close below it.
- Stop Loss: above the sweep swing high / FVG top + 0.25 * ATR.
- Targets tested:
  - `2.00R` fixed
  - `2.44R` fixed (exact R:R shown on the TradingView reel: +5,615 / -2,305)
  - `OppLow` (opposing session low = morning/ORB low so far, clamped >= 0.6%)

Tested on BOTH 5m and 15m across 995 liquid NSE symbols x 579 sessions (2024-06 -> 2026-10).
Dual friction: 0.06% (charges only) and 0.12% (realistic charges + slippage).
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
OUT_PATH = ROOT / "data" / "genuine_backtest_reel_ict_kz.json"

SPLIT_DATE = "2025-10-01"
TARGETS = ("2.00R", "2.44R", "OppLow")
COST_LOW = 0.0006
COST_REAL = 0.0012

VARIANTS = [
    "5m_Reel_ORB_FVG_Direct_S",
    "5m_Reel_PDH_FVG_Direct_S",
    "5m_Reel_PrevAft_FVG_Direct_S",
    "5m_Reel_PDH_FVG_Retest_S",
    "5m_Reel_PDH_FVG_RVOL2_S",
    "5m_Reel_PDH_FVG_RVOL2_VWAP_S",
    "15m_Reel_PDH_FVG_Direct_S",
    "15m_Reel_PDH_FVG_RVOL2_VWAP_S",
    "5m_Reel_PDL_FVG_Direct_L",
    "15m_Reel_PDL_FVG_Direct_L",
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


def sim_1m(bars_1m, start_idx, side, ep, sl, tgt_spec, opp_lvl, cost):
    risk = (sl - ep) if side == "SHORT" else (ep - sl)
    if risk <= 0 or ep <= 0 or start_idx >= len(bars_1m):
        return None
    if tgt_spec == "OppLow":
        if side == "SHORT":
            tgt = opp_lvl if opp_lvl < ep - ep * 0.005 else (ep - 2.0 * risk)
        else:
            tgt = opp_lvl if opp_lvl > ep + ep * 0.005 else (ep + 2.0 * risk)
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


def _build_tf(candles, tf_min):
    day_bars = {}
    buckets = {}
    day_1m = {}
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
        b0 = m0 - ((m0 - 555) % tf_min)
        key = (d, b0)
        st = buckets.get(key)
        if st is None:
            buckets[key] = [d, f"{b0 // 60:02d}:{b0 % 60:02d}", o, h, l, cl, v, m_idx]
        else:
            if h > st[3]: st[3] = h
            if l < st[4]: st[4] = l
            st[5] = cl
            st[6] += v
            st[7] = m_idx
    for key in sorted(buckets.keys()):
        d, t, o, h, l, cl, v, end_idx = buckets[key]
        day_bars.setdefault(d, []).append((t, o, h, l, cl, v, end_idx))
    return day_1m, day_bars


def _run_tf(tf_label, day_1m, day_bars, split_date, results):
    s_dates = sorted(day_bars.keys())
    vol_buf = []
    tr_buf = []
    atr = None
    prev_c = None
    prev_pdh = 0.0
    prev_pdl = 0.0
    prev_aft_hi = 0.0

    for d in s_dates:
        bars = day_bars[d]
        m1 = day_1m[d]
        if len(bars) < 8:
            continue
        pdh, pdl, aft_hi = prev_pdh, prev_pdl, prev_aft_hi
        # 15m Opening Range High & Low (09:15-09:29)
        orb_bars = [b for b in bars if b[0] < "09:30"]
        orb_hi = max(b[2] for b in orb_bars) if orb_bars else 0.0
        orb_lo = min(b[3] for b in orb_bars) if orb_bars else 0.0
        is_oos = (d >= split_date)
        taken = set()

        cpv = 0.0
        cv = 0.0
        sw_pdh = sw_orb = sw_aft = sw_pdl = False
        pdh_hi = orb_sw_hi = aft_sw_hi = 0.0
        pdh_bar = orb_bar = aft_bar = pdl_bar = -1
        pdh_vr = 0.0
        pdl_lo = 1e18
        pending_fvg = None  # (lo, hi, sw_hi, created_idx)
        day_lo = 1e18
        day_hi = 0.0

        for idx, (t, o, h, l, cl, v, end_m1) in enumerate(bars):
            cpv += ((h + l + cl) / 3.0) * v
            cv += v
            vw = (cpv / cv) if cv > 0 else 0.0

            tr = (h - l) if prev_c is None else max(h - l, abs(h - prev_c), abs(l - prev_c))
            if atr is None:
                tr_buf.append(tr)
                if len(tr_buf) == 14:
                    atr = sum(tr_buf) / 14.0
            else:
                atr = (atr * 13.0 + tr) / 14.0
            prev_c = cl

            v20 = (sum(vol_buf[-20:]) / 20.0) if len(vol_buf) >= 20 else 0.0
            vol_buf.append(v)
            vr = (v / v20) if v20 > 0 else 0.0

            if l < day_lo: day_lo = l
            if h > day_hi: day_hi = h

            next_m1 = end_m1 + 1
            if pdh <= 0 or pdl <= 0 or atr is None or atr <= 0 or next_m1 >= len(m1):
                continue

            # Track sweeps during Killzone (09:30 - 11:00 IST)
            if "09:30" <= t <= "11:00":
                if not sw_pdh and h > pdh:
                    sw_pdh = True; pdh_hi = h; pdh_bar = idx; pdh_vr = vr if vr <= 20.0 else 0.0
                elif sw_pdh and h > pdh_hi and idx - pdh_bar <= 3:
                    pdh_hi = h
                    if vr > pdh_vr and vr <= 20.0: pdh_vr = vr

                if not sw_orb and orb_hi > 0 and h > orb_hi:
                    sw_orb = True; orb_sw_hi = h; orb_bar = idx
                elif sw_orb and h > orb_sw_hi and idx - orb_bar <= 3:
                    orb_sw_hi = h

                if not sw_aft and aft_hi > 0 and h > aft_hi:
                    sw_aft = True; aft_sw_hi = h; aft_bar = idx
                elif sw_aft and h > aft_sw_hi and idx - aft_bar <= 3:
                    aft_sw_hi = h

                if not sw_pdl and l < pdl:
                    sw_pdl = True; pdl_lo = l; pdl_bar = idx
                elif sw_pdl and l < pdl_lo and idx - pdl_bar <= 3:
                    pdl_lo = l

            if not ("09:30" <= t <= "11:30") or idx < 2:
                continue

            ep = m1[next_m1][1]
            if ep <= 0:
                continue

            def emit(vid, side, sl_px, opp):
                if vid in taken or f"{vid}_2.00R" not in results:
                    return
                rp = ((sl_px - ep) / ep) if side == "SHORT" else ((ep - sl_px) / ep)
                if not (0.004 <= rp <= 0.035):
                    return
                taken.add(vid)
                for ts in TARGETS:
                    rl = sim_1m(m1, next_m1, side, ep, sl_px, ts, opp, COST_LOW)
                    rr = sim_1m(m1, next_m1, side, ep, sl_px, ts, opp, COST_REAL)
                    if rl is not None and rr is not None:
                        results[f"{vid}_{ts}"].append((d, t, is_oos, rl[0], rl[1], rr[0], rr[1]))

            _, _, h2, l2, _, _, _ = bars[idx - 2]
            is_bear_fvg = (h < l2 and (l2 - h) / cl >= 0.001)
            is_bull_fvg = (l > h2 and (l - h2) / cl >= 0.001)

            if is_bear_fvg and cl < o:
                if sw_pdh and idx >= pdh_bar and idx - pdh_bar <= 5:
                    sl_s = pdh_hi + 0.25 * atr
                    opp_s = orb_lo if orb_lo > 0 else day_lo
                    emit(f"{tf_label}_Reel_PDH_FVG_Direct_S", "SHORT", sl_s, opp_s)
                    if pending_fvg is None and tf_label == "5m":
                        pending_fvg = (h, l2, sl_s, idx, opp_s)
                    if pdh_vr >= 2.0:
                        emit(f"{tf_label}_Reel_PDH_FVG_RVOL2_S", "SHORT", sl_s, opp_s)
                        if vw > 0 and cl < vw:
                            emit(f"{tf_label}_Reel_PDH_FVG_RVOL2_VWAP_S", "SHORT", sl_s, opp_s)
                if tf_label == "5m" and sw_orb and idx >= orb_bar and idx - orb_bar <= 5:
                    emit("5m_Reel_ORB_FVG_Direct_S", "SHORT", orb_sw_hi + 0.25 * atr, orb_lo or day_lo)
                if tf_label == "5m" and sw_aft and idx >= aft_bar and idx - aft_bar <= 5:
                    emit("5m_Reel_PrevAft_FVG_Direct_S", "SHORT", aft_sw_hi + 0.25 * atr, orb_lo or day_lo)

            if tf_label == "5m" and pending_fvg is not None:
                f_lo, f_hi, sl_s, c_idx, opp_s = pending_fvg
                if idx > c_idx and idx - c_idx <= 6 and h >= f_lo and cl < f_hi and cl < o:
                    emit("5m_Reel_PDH_FVG_Retest_S", "SHORT", sl_s, opp_s)

            if is_bull_fvg and cl > o and sw_pdl and idx >= pdl_bar and idx - pdl_bar <= 5:
                emit(f"{tf_label}_Reel_PDL_FVG_Direct_L", "LONG", pdl_lo - 0.25 * atr, orb_hi or day_hi)

        prev_pdh = max(x[2] for x in bars)
        prev_pdl = min(x[3] for x in bars)
        aft_bars = [x for x in bars if "13:00" <= x[0] <= "15:15"]
        prev_aft_hi = max(x[2] for x in aft_bars) if aft_bars else prev_pdh

    return s_dates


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

        day_1m_5, day_5m = _build_tf(candles, 5)
        if not day_1m_5:
            continue
        syms_ok += 1
        dates_seen.update(_run_tf("5m", day_1m_5, day_5m, split_date, results))

        day_1m_15, day_15m = _build_tf(candles, 15)
        _run_tf("15m", day_1m_15, day_15m, split_date, results)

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
    print(f"Running Reel @mr._futures ICT Killzone+FVG zero-bias backtest on {len(items)} NSE symbols...", flush=True)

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

    report = {"source_reel": "https://www.instagram.com/reel/DhN4u16ARJ4/", "creator": "@mr._futures", "symbols": total_syms, "sessions": len(dates), "from": dates[0], "to": dates[-1], "split_date": SPLIT_DATE, "variants": {}}
    print(f"{'Variant':<31} {'Tgt':>6} | {'N':>5} {'/d':>5} | {'WR%':>5} {'TP%':>5} {'SL%':>5} | {'PF.06':>5} {'PF.12':>5} | {'TR.12':>5} {'OOS.12':>6} | {'E(R).12':>8} {'TotR':>7} {'DD':>6}")
    print("=" * 132)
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
                f"{v:<31} {ts:>6} | {a12['n']:>5} {a12['per_d']:>5.2f} | {a12['wr']:>4.1f}% {a12['tp_pct']:>4.1f}% {a12['sl_pct']:>4.1f}% | "
                f"{a06['pf']:>5.2f} {a12['pf']:>5.2f} | {tr12['pf']:>5.2f} {oo12['pf']:>6.2f} | {a12['er']:>+8.4f} {a12['tot_r']:>+7.1f} {a12['dd_r']:>5.1f}R"
            )
    OUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved -> {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
