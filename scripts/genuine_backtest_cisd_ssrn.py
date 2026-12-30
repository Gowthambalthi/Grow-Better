"""Zero-Bias Genuine Backtest of the TRUE CISD (Change in State of Delivery) Strategy.

Exact mechanical rules (candle bodies & opening prices, ignoring wicks):
- Bearish CISD (SHORT):
  1. Price sweeps above PDH (buy-side liquidity pool).
  2. Identify the final consecutive sequence of bullish (close > open) candles
     that drove price into that sweep extreme high.
  3. `cisd_level` = OPEN price of the VERY FIRST candle in that bullish sequence.
  4. Trigger: a subsequent candle full-body CLOSES < `cisd_level` (within 8 bars).
  5. Stop Loss: sweep extreme high + 0.25 * ATR15.
- Bullish CISD (LONG): symmetric after PDL sweep (final consecutive bearish sequence,
  full-body CLOSE > opening price of first bearish candle).

Variants tested (on BOTH 15m and 5m structures, 1.50R & 2.00R targets):
1. `CISD_S_Raw`        — pure PDH sweep + body close < cisd_level (SHORT)
2. `CISD_S_VWAP`       — + Close < VWAP
3. `CISD_S_RVOL2`      — + sweep RVOL >= 2.0x (capped <= 20x)
4. `CISD_S_RVOL2_VWAP` — + sweep RVOL >= 2.0x & Close < VWAP
5. `CISD_S_HTF_Red`    — + prior day closed red (HTF bearish bias)
6. `CISD_S_Retest`     — conservative entry on retest of cisd_level after break
7. `CISD_L_Raw`        — pure PDL sweep + body close > cisd_level (LONG)
8. `CISD_L_VWAP`       — + Close > VWAP
9. `CISD_L_RVOL2_VWAP` — + sweep RVOL >= 2.0x & Close > VWAP

Zero-bias execution:
- Full 995 liquid NSE symbols (`data/universe_filtered.json`)
- Full 579 sessions (`data/ohlcv_1m_full/*.json`, 2024-06-05 -> 2026-10-06)
- Entry at **next 1-minute bar OPEN** after confirmation close
- SL/TP checked chronologically on **1-minute bars** (SL-first) through 15:15 EOD
- Dual friction: `0.06%` (charges only) and `0.12%` (charges + slippage)
- Train `< 2025-10-01` (329d) vs OOS Holdout `>= 2025-10-01` (250d)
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
OUT_PATH = ROOT / "data" / "genuine_backtest_cisd_ssrn.json"

SPLIT_DATE = "2025-10-01"
TARGETS = (1.00, 1.50, 2.00)
COST_LOW = 0.0006
COST_REAL = 0.0012

VARIANTS = [
    "15m_CISD_S_Raw",
    "15m_CISD_S_VWAP",
    "15m_CISD_S_RVOL2",
    "15m_CISD_S_RVOL2_VWAP",
    "15m_CISD_S_HTF_Red",
    "15m_CISD_S_Retest",
    "15m_CISD_L_Raw",
    "15m_CISD_L_VWAP",
    "15m_CISD_L_RVOL2_VWAP",
    "5m_CISD_S_Raw",
    "5m_CISD_S_RVOL2_VWAP",
    "5m_CISD_L_Raw",
    "5m_CISD_L_RVOL2_VWAP",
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
    dist = max(r_tgt * risk, ep * 0.005)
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


def _find_cisd_origin(bars, peak_idx, want_bull_seq):
    """Walk back from peak_idx to find the FIRST candle's OPEN of the final consecutive sequence."""
    j = peak_idx
    # Step back at most 1 bar if peak bar itself reversed
    if want_bull_seq:
        while j >= 0 and bars[j][4] <= bars[j][1] and peak_idx - j <= 1:
            j -= 1
        if j < 0 or bars[j][4] <= bars[j][1]:
            return 0.0
        while j > 0 and bars[j - 1][4] > bars[j - 1][1]:
            j -= 1
        return bars[j][1]  # OPEN of first bullish candle
    else:
        while j >= 0 and bars[j][4] >= bars[j][1] and peak_idx - j <= 1:
            j -= 1
        if j < 0 or bars[j][4] >= bars[j][1]:
            return 0.0
        while j > 0 and bars[j - 1][4] < bars[j - 1][1]:
            j -= 1
        return bars[j][1]  # OPEN of first bearish candle


def _run_tf(tf_label, day_1m, day_bars, split_date, results):
    s_dates = sorted(day_bars.keys())
    vol_buf = []
    tr_buf = []
    atr = None
    prev_c = None
    prev_pdh = 0.0
    prev_pdl = 0.0
    prior_red = False

    for d in s_dates:
        bars = day_bars[d]
        m1 = day_1m[d]
        if len(bars) < 6:
            continue
        pdh, pdl = prev_pdh, prev_pdl
        is_oos = (d >= split_date)
        taken = set()

        cpv = 0.0
        cv = 0.0

        # Active sweep state
        bsl_lvl = 0.0
        bsl_hi = 0.0
        bsl_bar = -1
        bsl_vr = 0.0
        bsl_confirmed = False
        bsl_conf_bar = -1

        ssl_lvl = 0.0
        ssl_lo = 1e18
        ssl_bar = -1
        ssl_vr = 0.0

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

            next_m1 = end_m1 + 1
            if pdh <= 0 or pdl <= 0 or atr is None or atr <= 0 or next_m1 >= len(m1):
                continue

            # Detect fresh BSL sweep above PDH
            if bsl_bar < 0 and h > pdh and t <= "13:00" and vr <= 20.0:
                origin = _find_cisd_origin(bars, idx, want_bull_seq=True)
                if origin > 0:
                    bsl_lvl = origin
                    bsl_hi = h
                    bsl_bar = idx
                    bsl_vr = vr
            elif bsl_bar >= 0 and not bsl_confirmed and h > bsl_hi and idx - bsl_bar <= 3:
                bsl_hi = h
                origin = _find_cisd_origin(bars, idx, want_bull_seq=True)
                if origin > 0:
                    bsl_lvl = origin
                if vr > bsl_vr and vr <= 20.0:
                    bsl_vr = vr

            # Detect fresh SSL sweep below PDL
            if ssl_bar < 0 and l < pdl and t <= "13:00" and vr <= 20.0:
                origin = _find_cisd_origin(bars, idx, want_bull_seq=False)
                if origin > 0:
                    ssl_lvl = origin
                    ssl_lo = l
                    ssl_bar = idx
                    ssl_vr = vr
            elif ssl_bar >= 0 and l < ssl_lo and idx - ssl_bar <= 3:
                ssl_lo = l
                origin = _find_cisd_origin(bars, idx, want_bull_seq=False)
                if origin > 0:
                    ssl_lvl = origin
                if vr > ssl_vr and vr <= 20.0:
                    ssl_vr = vr

            if not ("09:30" <= t <= "14:30"):
                continue
            ep = m1[next_m1][1]
            if ep <= 0:
                continue

            def emit(vid, side, sl_px):
                if vid in taken or f"{vid}_1.00R" not in results:
                    return
                rp = ((sl_px - ep) / ep) if side == "SHORT" else ((ep - sl_px) / ep)
                if not (0.004 <= rp <= 0.035):
                    return
                taken.add(vid)
                for rt in TARGETS:
                    rl = sim_1m(m1, next_m1, side, ep, sl_px, rt, COST_LOW)
                    rr = sim_1m(m1, next_m1, side, ep, sl_px, rt, COST_REAL)
                    if rl is not None and rr is not None:
                        results[f"{vid}_{rt:.2f}R"].append((d, t, is_oos, rl[0], rl[1], rr[0], rr[1]))

            # Bearish CISD confirmation: FULL BODY CLOSE < bsl_lvl
            if bsl_bar >= 0 and not bsl_confirmed and idx >= bsl_bar and idx - bsl_bar <= 8 and cl < bsl_lvl and cl < o:
                bsl_confirmed = True
                bsl_conf_bar = idx
                sl_s = bsl_hi + 0.25 * atr
                emit(f"{tf_label}_CISD_S_Raw", "SHORT", sl_s)
                if vw > 0 and cl < vw:
                    emit(f"{tf_label}_CISD_S_VWAP", "SHORT", sl_s)
                if bsl_vr >= 2.0:
                    emit(f"{tf_label}_CISD_S_RVOL2", "SHORT", sl_s)
                    if vw > 0 and cl < vw:
                        emit(f"{tf_label}_CISD_S_RVOL2_VWAP", "SHORT", sl_s)
                if prior_red:
                    emit(f"{tf_label}_CISD_S_HTF_Red", "SHORT", sl_s)

            # Conservative retest of bsl_lvl after CISD confirmation
            if tf_label == "15m" and bsl_confirmed and idx > bsl_conf_bar and idx - bsl_conf_bar <= 6:
                if h >= bsl_lvl and cl < bsl_lvl and cl < o:
                    emit("15m_CISD_S_Retest", "SHORT", bsl_hi + 0.25 * atr)

            # Bullish CISD confirmation: FULL BODY CLOSE > ssl_lvl
            if ssl_bar >= 0 and idx >= ssl_bar and idx - ssl_bar <= 8 and cl > ssl_lvl and cl > o:
                sl_l = ssl_lo - 0.25 * atr
                emit(f"{tf_label}_CISD_L_Raw", "LONG", sl_l)
                if vw > 0 and cl > vw:
                    emit(f"{tf_label}_CISD_L_VWAP", "LONG", sl_l)
                if ssl_vr >= 2.0 and vw > 0 and cl > vw:
                    emit(f"{tf_label}_CISD_L_RVOL2_VWAP", "LONG", sl_l)

        prev_pdh = max(x[2] for x in bars)
        prev_pdl = min(x[3] for x in bars)
        prior_red = bars[-1][4] < bars[0][1]

    return s_dates


def _worker(args):
    chunk, split_date = args
    results = {f"{v}_{rt:.2f}R": [] for v in VARIANTS for rt in TARGETS}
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

        day_1m_15, day_15m = _build_tf(candles, 15)
        if not day_1m_15:
            continue
        syms_ok += 1
        dates_seen.update(_run_tf("15m", day_1m_15, day_15m, split_date, results))

        day_1m_5, day_5m = _build_tf(candles, 5)
        _run_tf("5m", day_1m_5, day_5m, split_date, results)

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
    print(f"Running TRUE CISD (Change in State of Delivery) zero-bias 1m-fill backtest on {len(items)} NSE symbols...", flush=True)

    merged = {f"{v}_{rt:.2f}R": [] for v in VARIANTS for rt in TARGETS}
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
    print(f"{'Variant':<26} {'Tgt':>5} | {'N':>5} {'/d':>5} | {'WR%':>5} {'TP%':>5} {'SL%':>5} | {'PF.06':>5} {'PF.12':>5} | {'TR.12':>5} {'OOS.12':>6} | {'E(R).12':>8} {'TotR':>7} {'DD':>6}")
    print("=" * 126)
    for v in VARIANTS:
        report["variants"][v] = {}
        for rt in TARGETS:
            k = f"{v}_{rt:.2f}R"
            rows = merged[k]
            tr_rows = [x for x in rows if not x[2]]
            oos_rows = [x for x in rows if x[2]]
            a06 = calc_stats(rows, len(dates), 4, 3)
            a12 = calc_stats(rows, len(dates), 6, 5)
            tr12 = calc_stats(tr_rows, tr_days, 6, 5)
            oo12 = calc_stats(oos_rows, oos_days, 6, 5)
            report["variants"][v][f"{rt:.2f}R"] = {"all_006": a06, "all_012": a12, "train_012": tr12, "oos_012": oo12}
            print(
                f"{v:<26} {rt:>4.2f}R | {a12['n']:>5} {a12['per_d']:>5.2f} | {a12['wr']:>4.1f}% {a12['tp_pct']:>4.1f}% {a12['sl_pct']:>4.1f}% | "
                f"{a06['pf']:>5.2f} {a12['pf']:>5.2f} | {tr12['pf']:>5.2f} {oo12['pf']:>6.2f} | {a12['er']:>+8.4f} {a12['tot_r']:>+7.1f} {a12['dd_r']:>5.1f}R"
            )
    OUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved -> {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
