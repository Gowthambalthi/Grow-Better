"""Definitive Zero-Bias Genuine Backtest on Full 1,006 NSE Universe (1-Minute Fills).

Fixes every source of mismatch/bias across older backtest scripts:
1. Single unified dataset: `data/ohlcv_1m_full/*.json` (~28 months, 2024-06 -> 2026-10)
   for the full liquid NSE universe (`data/universe_filtered.json`).
2. Strict causality (NO lookahead):
   - Indicators (`ATR15` Wilder-14, `bars20` RVOL capped <= 20x, `EMA50`, `PDH`,
     `H3`, `EQH_10d`, `prev_day_avg_v`, `prior_red`, `ORB`) use strictly prior bars.
   - Signal triggers on 15m bar close; entry fills at the **next 1-minute bar OPEN**.
   - SL/TP checked chronologically on **1-minute bars** through 15:15 EOD exit.
   - If a 1m bar touches BOTH SL and TP, SL is assumed first (pessimistic).
3. Dual friction reporting:
   - `0.06%` round-trip (fees only, matching older scripts)
   - `0.12%` round-trip (realistic fees + slippage)
4. Strict chronological Train (< 2025-10-01) vs OOS Holdout (>= 2025-10-01).
5. Full stats: n, WR% (95% Wilson CI), TP%, SL%, EOD%, PF, E(R) (95% CI), TotR, MaxDD(R).
   R-multiple definition: R = Net PnL / Initial Cash Risk.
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
FNO_PATH = ROOT / "data" / "fno_underlyings.json"
DIR_1M = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "genuine_backtest_all_true.json"

SPLIT_DATE = "2025-10-01"
TARGETS = (0.75, 1.00, 1.25, 1.50)
COST_LOW = 0.0006   # 0.06% round-trip (charges only)
COST_REAL = 0.0012  # 0.12% round-trip (charges + slippage)

STRATEGIES = [
    "L1_Pure_Liq_Sweep",          # PDH sweep, vr>=2.0, w>=0.70, pierce>=0.15*ATR15
    "L2_EQH_10d_Unbroken",        # 10D EQH unbroken sweep, vr>=1.5, w>=0.70, pierce>=0.15*ATR15
    "L3_PDH_ORB_DS_0930",         # |PDH-ORB|<=0.8%, vr>=1.5, 09:30-09:59, w>=0.60
    "L4_PDH_ORB_DS_1000",         # |PDH-ORB|<=0.8%, vr>=1.5, 10:00-11:30, w>=0.70
    "C1_PDH_Only",                # PDH sweep, vr>=req(1.5 FNO/2.0 cash), w>=0.70, pierce>=0.15*ATR15
    "C3_PDH+VWAP+5mD10",          # C1 + BelowVWAP + 5mDelta <= -10%
    "C4_PDH+VWAP+5mD10+PDRVOL2",  # C3 + prev-day RVOL >= 2.0x
    "C7_PDH+H3+VWAP+5mD10+PDRVOL2",  # C4 + also sweeps H3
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


def find_eqh_10d(prior_highs, tol=0.003):
    if len(prior_highs) < 10:
        return 0.0
    w = prior_highs[-10:]
    mx = max(w)
    best = 0.0
    for hi in w:
        if hi <= 0:
            continue
        cl = [x for x in w if abs(x - hi) / hi <= tol]
        if len(cl) >= 2:
            c_hi = max(cl)
            if mx <= c_hi * (1.0 + tol) and c_hi > best:
                best = c_hi
    return best


def find_eq_unbroken(vals, tol=0.003):
    pos = [x for x in vals if x > 0]
    if len(pos) < 2:
        return 0.0
    wm = max(pos)
    grp = [x for x in pos if (wm - x) / wm <= tol]
    return wm if len(grp) >= 2 else 0.0


def sim_1m_short(bars_1m, start_idx, ep, sl, r_tgt, cost):
    risk = sl - ep
    if risk <= 0 or ep <= 0 or start_idx >= len(bars_1m):
        return None
    tgt = ep - max(r_tgt * risk, ep * 0.005)
    # Exit at 15:15 close (or last available bar <= 15:15)
    ex_px = bars_1m[-1][4]
    out = "EOD"
    for j in range(start_idx, len(bars_1m)):
        tm, _, h, l, c = bars_1m[j]
        if h >= sl:
            ex_px = sl
            out = "SL"
            break
        if l <= tgt:
            ex_px = tgt
            out = "TP"
            break
        if tm >= "15:15":
            ex_px = c
            out = "EOD"
            break
    net_ret = (ep - ex_px) / ep - cost
    r_mult = (net_ret * ep) / risk
    return out, r_mult


def _worker(args):
    chunk, split_date = args
    results = {f"{s}_{rt:.2f}R": [] for s in STRATEGIES for rt in TARGETS}
    dates_seen = set()
    syms_ok = 0

    for sym, is_fno in chunk:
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

        # Build per-day 1m list & 15m bars (with exact end_1m_idx pointer)
        day_1m = {}
        day_15m = {}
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
            off = m0 - b0
            key = (d, b0)
            sd = v if cl > o else (-v if cl < o else 0.0)
            st = cur_buckets.get(key)
            if st is None:
                cur_buckets[key] = [
                    d, f"{b0 // 60:02d}:{b0 % 60:02d}", o, h, l, cl, v,
                    sd if off >= 10 else 0.0, v if off >= 10 else 0.0, m_idx
                ]
            else:
                if h > st[3]: st[3] = h
                if l < st[4]: st[4] = l
                st[5] = cl
                st[6] += v
                if off >= 10:
                    st[7] += sd
                    st[8] += v
                st[9] = m_idx

        if not day_1m:
            continue
        syms_ok += 1

        for key in sorted(cur_buckets.keys()):
            d, t, o, h, l, cl, v, sd5, v5, end_idx = cur_buckets[key]
            d5 = (sd5 / v5 * 100.0) if v5 > 0 else 0.0
            day_15m.setdefault(d, []).append((t, o, h, l, cl, v, d5, end_idx))

        s_dates = sorted(day_15m.keys())
        for d in s_dates:
            dates_seen.add(d)

        req_vr_c = 1.5 if is_fno else 2.0
        vol_buf = []
        tr_buf = []
        atr15 = None
        prev_c = None
        day_highs = []
        day_closes = []
        prev_day_avg_v = 0.0

        for di, d in enumerate(s_dates):
            bars = day_15m[d]
            m1 = day_1m[d]
            if len(bars) < 5:
                continue

            pdh = day_highs[-1] if di >= 1 and len(day_highs) >= 1 else 0.0
            h3 = max(day_highs[-3:]) if len(day_highs) >= 3 else 0.0
            eqh_10d = find_eqh_10d(day_highs) if len(day_highs) >= 10 else 0.0
            pd_ret = (
                (day_closes[-1] - day_closes[-2]) / day_closes[-2] * 100.0
                if len(day_closes) >= 2 and day_closes[-2] > 0 else 0.0
            )
            orb_hi = bars[0][2] if bars[0][0] == "09:15" else 0.0
            prior_hi = 0.0
            taken = set()
            cpv = 0.0
            cv = 0.0
            is_oos = (d >= split_date)

            for idx, (t, o, h, l, cl, v, d5, end_m1) in enumerate(bars):
                # Causal VWAP
                cpv += ((h + l + cl) / 3.0) * v
                cv += v
                vw = (cpv / cv) if cv > 0 else 0.0

                # Causal Wilder ATR15
                tr = (h - l) if prev_c is None else max(h - l, abs(h - prev_c), abs(l - prev_c))
                if atr15 is None:
                    tr_buf.append(tr)
                    if len(tr_buf) == 14:
                        atr15 = sum(tr_buf) / 14.0
                else:
                    atr15 = (atr15 * 13.0 + tr) / 14.0
                prev_c = cl

                # Strictly prior 20-bar volume baseline
                v20 = (sum(vol_buf[-20:]) / 20.0) if len(vol_buf) >= 20 else 0.0
                vol_buf.append(v)

                next_m1 = end_m1 + 1
                if (atr15 is None or atr15 <= 0 or v20 <= 0 or next_m1 >= len(m1)
                        or not ("09:30" <= t <= "14:45")):
                    if h > prior_hi:
                        prior_hi = h
                    continue

                vr = v / v20
                if vr <= 0 or vr > 20.0:
                    if h > prior_hi:
                        prior_hi = h
                    continue

                rng = h - l
                if rng <= 0:
                    if h > prior_hi:
                        prior_hi = h
                    continue

                hi_w = (h - max(o, cl)) / rng
                sl = h + 0.5 * atr15
                ep = m1[next_m1][1]  # strictly next 1m bar OPEN (zero lookahead)
                if ep <= 0:
                    if h > prior_hi:
                        prior_hi = h
                    continue
                risk_pct = (sl - ep) / ep
                valid_risk = (0.005 <= risk_pct <= 0.035)
                valid_risk_c = (0.003 <= risk_pct <= 0.035)

                fired = []
                # --- Live 4 Sweep Engines (with pd_ret <= 1.5% filter) ---
                if pd_ret <= 1.5 and "09:30" <= t <= "11:30":
                    # L1: Pure Liq Sweep
                    if (t <= "11:15" and pdh > 0 and prior_hi < pdh and vr >= 2.0
                            and h > pdh and cl < pdh and hi_w >= 0.70
                            and (h - pdh) >= 0.15 * atr15 and valid_risk):
                        fired.append("L1_Pure_Liq_Sweep")

                    # L2: EQH 10D Unbroken
                    if (eqh_10d > 0 and t <= "11:15" and prior_hi < eqh_10d and vr >= 1.5
                            and h > eqh_10d and cl < eqh_10d and hi_w >= 0.70
                            and (h - eqh_10d) >= 0.15 * atr15 and valid_risk):
                        fired.append("L2_EQH_10d_Unbroken")

                    # L3 & L4: PDH+ORB Double-Sweep
                    if orb_hi > 0 and pdh > 0 and abs(pdh - orb_hi) / pdh <= 0.008 and vr >= 1.5:
                        ds_hi, ds_lo = max(pdh, orb_hi), min(pdh, orb_hi)
                        if h > ds_hi and cl < ds_lo and valid_risk:
                            if "09:30" <= t <= "09:59" and hi_w >= 0.60:
                                fired.append("L3_PDH_ORB_DS_0930")
                            if "10:00" <= t <= "11:30" and hi_w >= 0.70:
                                fired.append("L4_PDH_ORB_DS_1000")

                # --- Confluence Combos C1, C3, C4, C7 (09:30 - 14:45) ---
                if (pdh > 0 and vr >= req_vr_c and hi_w >= 0.70
                        and h > pdh and cl < pdh and (h - pdh) >= 0.15 * atr15
                        and not (orb_hi > 0 and orb_hi >= pdh) and valid_risk_c):
                    pd_vr = (v / prev_day_avg_v) if prev_day_avg_v > 0 else 0.0
                    f_vwap = (vw > 0 and cl < vw)
                    f_d10 = (d5 <= -10.0)
                    f_pdr = (pd_vr >= 2.0)
                    f_h3 = (h3 > 0 and h > h3 and cl < h3)

                    fired.append("C1_PDH_Only")
                    if f_vwap and f_d10:
                        fired.append("C3_PDH+VWAP+5mD10")
                        if f_pdr:
                            fired.append("C4_PDH+VWAP+5mD10+PDRVOL2")
                            if f_h3:
                                fired.append("C7_PDH+H3+VWAP+5mD10+PDRVOL2")

                for sid in fired:
                    if sid in taken:
                        continue
                    taken.add(sid)
                    for rt in TARGETS:
                        res_low = sim_1m_short(m1, next_m1, ep, sl, rt, COST_LOW)
                        res_real = sim_1m_short(m1, next_m1, ep, sl, rt, COST_REAL)
                        if res_low is not None and res_real is not None:
                            out_l, r_l = res_low
                            out_r, r_r = res_real
                            results[f"{sid}_{rt:.2f}R"].append((d, t, is_oos, out_l, r_l, out_r, r_r))

                if h > prior_hi:
                    prior_hi = h

            day_highs.append(max(x[2] for x in bars))
            day_closes.append(bars[-1][4])
            bars_pre315 = [x[5] for x in bars if x[0] < "15:15"]
            if bars_pre315:
                prev_day_avg_v = sum(bars_pre315) / len(bars_pre315)

    return syms_ok, sorted(dates_seen), results


def calc_stats(rows, sessions, r_idx, out_idx):
    n = len(rows)
    if n == 0:
        return {"n": 0, "per_d": 0.0, "wr": 0.0, "wr_ci": [0, 0], "tp_pct": 0.0, "sl_pct": 0.0, "eod_pct": 0.0, "pf": 0.0, "er": 0.0, "er_ci": [0, 0], "tot_r": 0.0, "dd_r": 0.0}
    rs = [x[r_idx] for x in rows]
    outs = [x[out_idx] for x in rows]
    wins = sum(1 for r in rs if r > 0)
    gp = sum(r for r in rs if r > 0)
    gl = abs(sum(r for r in rs if r <= 0))
    er, er_ci = mean_ci(rs)
    eq = peak = dd = 0.0
    for x in sorted(rows, key=lambda z: (z[0], z[1])):
        eq += x[r_idx]
        if eq > peak:
            peak = eq
        if peak - eq > dd:
            dd = peak - eq
    return {
        "n": n,
        "per_d": round(n / max(1, sessions), 2),
        "wr": round(wins / n * 100.0, 1),
        "wr_ci": wilson_ci(wins, n),
        "tp_pct": round(outs.count("TP") / n * 100.0, 1),
        "sl_pct": round(outs.count("SL") / n * 100.0, 1),
        "eod_pct": round(outs.count("EOD") / n * 100.0, 1),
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
    fno_raw = orjson.loads(FNO_PATH.read_bytes()) if FNO_PATH.exists() else []
    fno_set = set(fno_raw.get("symbols") or fno_raw if isinstance(fno_raw, dict) else fno_raw)
    items = [(s, s in fno_set) for s in symbols if (DIR_1M / f"{s}.json").exists()]

    nw = max(2, min(8, os.cpu_count() or 4))
    chunks = [items[i::nw] for i in range(nw)]
    print(f"Running ZERO-BIAS 1m-fill genuine backtest on {len(items)} NSE symbols ({nw} workers)...", flush=True)

    merged = {f"{s}_{rt:.2f}R": [] for s in STRATEGIES for rt in TARGETS}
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

    report = {
        "symbols": total_syms,
        "sessions": len(dates),
        "from": dates[0],
        "to": dates[-1],
        "split_date": SPLIT_DATE,
        "train_sessions": tr_days,
        "oos_sessions": oos_days,
        "entry_model": "Next 1m bar OPEN after 15m signal bar close (zero lookahead)",
        "exit_model": "1m intrabar SL-first chronological scan, EOD exit at 15:15 close",
        "cost_low_pct": COST_LOW * 100.0,
        "cost_real_pct": COST_REAL * 100.0,
        "results": {},
    }

    print("=" * 124)
    print(f"{'Strategy':<34} {'Tgt':>5} | {'N':>4} | {'WR%':>5} {'TP%':>5} {'SL%':>5} {'EOD%':>5} | {'PF.06':>5} {'PF.12':>5} | {'TR.12':>5} {'OOS.12':>6} | {'E(R).12':>8} | {'TotR.12':>7}")
    print("-" * 124)
    for s in STRATEGIES:
        report["results"][s] = {}
        for rt in TARGETS:
            k = f"{s}_{rt:.2f}R"
            rows = merged[k]
            tr_rows = [x for x in rows if not x[2]]
            oos_rows = [x for x in rows if x[2]]
            a06 = calc_stats(rows, len(dates), 4, 3)
            a12 = calc_stats(rows, len(dates), 6, 5)
            tr12 = calc_stats(tr_rows, tr_days, 6, 5)
            oo12 = calc_stats(oos_rows, oos_days, 6, 5)
            report["results"][s][f"{rt:.2f}R"] = {
                "all_006": a06,
                "all_012": a12,
                "train_012": tr12,
                "oos_012": oo12,
            }
            print(
                f"{s:<34} {rt:>4.2f}R | {a12['n']:>4} | {a12['wr']:>4.1f}% {a12['tp_pct']:>4.1f}% {a12['sl_pct']:>4.1f}% {a12['eod_pct']:>4.1f}% | "
                f"{a06['pf']:>5.2f} {a12['pf']:>5.2f} | {tr12['pf']:>5.2f} {oo12['pf']:>6.2f} | {a12['er']:>+8.4f} | {a12['tot_r']:>+7.1f}"
            )
        print("-" * 124)

    OUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved -> {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
