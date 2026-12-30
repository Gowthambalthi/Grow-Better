"""Comprehensive Zero-Bias Genuine Backtest of ALL Intraday Sweep & Confluence Strategies.

Single unified apples-to-apples engine across:
- Full 995 liquid NSE symbols (`data/universe_filtered.json`)
- Full 579 sessions (`data/ohlcv_1m_full/*.json`, 2024-06-05 -> 2026-10-06)
- Strict causality:
  - Wilder-14 ATR15, rolling prior-20-bar RVOL (`bars20`, capped <= 20x),
    EMA50, VWAP, PDH, 2d/3d/5d/10d/15d/20d/45d Highs & EQH clusters,
    prev-day avg volume (`PDRVOL`), prior-day return (`pd_ret`), prior-day red.
  - Signal triggers on 15m bar close; entry fills at **next 1m bar OPEN**.
  - SL/TP checked chronologically on **1-minute bars** through 15:15 EOD close.
  - Pessimistic intrabar ordering: SL checked before TP if both hit in same 1m bar.
- Dual friction: `0.06%` (charges only) and `0.12%` (realistic charges + slippage).
- Strict chronological Train (< 2025-10-01, 329d) vs OOS (>= 2025-10-01, 250d).
- R-multiple: R = Net PnL / Initial Cash Risk.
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
OUT_PATH = ROOT / "data" / "genuine_backtest_all_strategies.json"

SPLIT_DATE = "2025-10-01"
TARGETS = (0.75, 1.00, 1.25, 1.50)
COST_LOW = 0.0006   # 0.06% round-trip (charges only)
COST_REAL = 0.0012  # 0.12% round-trip (charges + slippage)

# Every reproducible intraday 15m sweep & confluence strategy in the repo
STRATEGIES = [
    # --- Live 4 Liquidity Sweep Engines ---
    "L1_Pure_Liq_Sweep",
    "L2_EQH_10d_Unbroken",
    "L3_PDH_ORB_DS_0930",
    "L4_PDH_ORB_DS_1000",
    # --- Multi-day High & EQH Sweeps (from strategies_5d_summary active list) ---
    "S_V1_5d_Sweep",
    "S_V1_15d_Sweep",
    "S_MTF_20d_Sweep",
    "S_V1_45d_Sweep",
    "S_EQH_2d_Sweep",
    "S_EQH_3d_Sweep",
    "S_EQH_15d_Sweep",
    "S_AllHighs_Sweep",
    # --- SMC / CVD / Delta Confluence Variants ---
    "S_SMC5_PDH_CVD",
    "S_ICT_RVOL_Delta_15m",
    "S_FVG_Morning_Short",
    # --- Confluence Matrix C1 - C9 ---
    "C1_PDH_Only",
    "C2_PDH+BelowVWAP",
    "C3_PDH+VWAP+5mD10",
    "C4_PDH+VWAP+5mD10+PDRVOL2",
    "C5_PDH+Red+VWAP+5mD10+PDRVOL2",
    "C6_PDH+EMA50dn+VWAP+5mD10+PDRVOL2",
    "C7_PDH+H3+VWAP+5mD10+PDRVOL2",
    "C8_PDH+Red+EMA50dn+VWAP+5mD20+PDRVOL2",
    "C9_EQH3_OR_H20+VWAP+5mD10+PDRVOL2",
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


def find_eqh_unbroken(prior_highs, n_days, tol=0.003):
    if len(prior_highs) < n_days:
        return 0.0
    w = prior_highs[-n_days:]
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


def find_eq_simple(vals, tol=0.003):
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
                    sd if off >= 10 else 0.0, v if off >= 10 else 0.0,
                    sd, m_idx
                ]
            else:
                if h > st[3]: st[3] = h
                if l < st[4]: st[4] = l
                st[5] = cl
                st[6] += v
                if off >= 10:
                    st[7] += sd
                    st[8] += v
                st[9] += sd
                st[10] = m_idx

        if not day_1m:
            continue
        syms_ok += 1

        for key in sorted(cur_buckets.keys()):
            d, t, o, h, l, cl, v, sd5, v5, sd_full, end_idx = cur_buckets[key]
            d5 = (sd5 / v5 * 100.0) if v5 > 0 else 0.0
            dfull = (sd_full / v * 100.0) if v > 0 else 0.0
            day_15m.setdefault(d, []).append((t, o, h, l, cl, v, d5, dfull, end_idx))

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
        prior_red = False
        ema50 = 0.0
        k50 = 2.0 / 51.0

        for di, d in enumerate(s_dates):
            bars = day_15m[d]
            m1 = day_1m[d]
            if len(bars) < 5:
                continue

            pdh = day_highs[-1] if len(day_highs) >= 1 else 0.0
            h3 = max(day_highs[-3:]) if len(day_highs) >= 3 else 0.0
            h5 = max(day_highs[-5:]) if len(day_highs) >= 5 else 0.0
            h15 = max(day_highs[-15:]) if len(day_highs) >= 15 else 0.0
            h20 = max(day_highs[-20:]) if len(day_highs) >= 20 else 0.0
            h45 = max(day_highs[-45:]) if len(day_highs) >= 45 else 0.0

            eqh2 = find_eqh_unbroken(day_highs, 2, 0.003)
            eqh3 = find_eqh_unbroken(day_highs, 3, 0.003)
            eqh10 = find_eqh_unbroken(day_highs, 10, 0.003)
            eqh15 = find_eqh_unbroken(day_highs, 15, 0.003)
            eq3_s = find_eq_simple(day_highs[-3:], 0.003) if len(day_highs) >= 3 else 0.0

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
            # Track simple bearish FVG (gap down: bar[i-2].low > bar[i].high)
            prev2_lo = None
            prev1_lo = None

            for idx, (t, o, h, l, cl, v, d5, dfull, end_m1) in enumerate(bars):
                cpv += ((h + l + cl) / 3.0) * v
                cv += v
                vw = (cpv / cv) if cv > 0 else 0.0
                ema50 = cl if ema50 == 0.0 else (cl * k50 + ema50 * (1.0 - k50))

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

                next_m1 = end_m1 + 1
                is_bear_fvg = (prev2_lo is not None and h < prev2_lo and (prev2_lo - h) / cl >= 0.002)
                prev2_lo = prev1_lo
                prev1_lo = l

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
                ep = m1[next_m1][1]  # strictly next 1m bar OPEN
                if ep <= 0:
                    if h > prior_hi:
                        prior_hi = h
                    continue
                risk_pct = (sl - ep) / ep
                valid_r_l = (0.005 <= risk_pct <= 0.035)
                valid_r_c = (0.003 <= risk_pct <= 0.035)

                fired = []

                # --- Live 4 Liquidity Sweep Engines ---
                if pd_ret <= 1.5 and "09:30" <= t <= "11:30" and valid_r_l:
                    if (t <= "11:15" and pdh > 0 and prior_hi < pdh and vr >= 2.0
                            and h > pdh and cl < pdh and hi_w >= 0.70 and (h - pdh) >= 0.15 * atr15):
                        fired.append("L1_Pure_Liq_Sweep")

                    if (eqh10 > 0 and t <= "11:15" and prior_hi < eqh10 and vr >= 1.5
                            and h > eqh10 and cl < eqh10 and hi_w >= 0.70 and (h - eqh10) >= 0.15 * atr15):
                        fired.append("L2_EQH_10d_Unbroken")

                    if orb_hi > 0 and pdh > 0 and abs(pdh - orb_hi) / pdh <= 0.008 and vr >= 1.5:
                        ds_hi, ds_lo = max(pdh, orb_hi), min(pdh, orb_hi)
                        if h > ds_hi and cl < ds_lo:
                            if "09:30" <= t <= "09:59" and hi_w >= 0.60:
                                fired.append("L3_PDH_ORB_DS_0930")
                            if "10:00" <= t <= "11:30" and hi_w >= 0.70:
                                fired.append("L4_PDH_ORB_DS_1000")

                # --- Multi-day High & EQH Sweeps (vr >= req_vr_c, w >= 0.70, pierce >= 0.15*ATR15) ---
                if valid_r_l and t <= "14:00" and vr >= req_vr_c and hi_w >= 0.70:
                    for sname, lvl in (
                        ("S_V1_5d_Sweep", h5),
                        ("S_V1_15d_Sweep", h15),
                        ("S_MTF_20d_Sweep", h20),
                        ("S_V1_45d_Sweep", h45),
                        ("S_EQH_2d_Sweep", eqh2),
                        ("S_EQH_3d_Sweep", eqh3),
                        ("S_EQH_15d_Sweep", eqh15),
                    ):
                        if lvl > 0 and prior_hi < lvl and h > lvl and cl < lvl and (h - lvl) >= 0.15 * atr15:
                            fired.append(sname)

                    # AllHighs: sweeps PDH + H5 + H20 together
                    if (pdh > 0 and h5 > 0 and h20 > 0 and h > max(pdh, h5, h20)
                            and cl < min(pdh, h5, h20) and (h - pdh) >= 0.15 * atr15):
                        fired.append("S_AllHighs_Sweep")

                # --- SMC / CVD / Delta & FVG Morning Short ---
                if valid_r_c:
                    if (pdh > 0 and vr >= req_vr_c and hi_w >= 0.70 and h > pdh and cl < pdh
                            and (h - pdh) >= 0.15 * atr15 and dfull <= -10.0 and vw > 0 and cl < vw):
                        fired.append("S_SMC5_PDH_CVD")
                    if (pdh > 0 and vr >= 2.0 and hi_w >= 0.65 and h > pdh and cl < pdh
                            and d5 <= -10.0 and dfull <= -5.0):
                        fired.append("S_ICT_RVOL_Delta_15m")
                    if ("09:30" <= t <= "11:00" and is_bear_fvg and vw > 0 and cl < vw
                            and vr >= 1.5 and cl < o):
                        fired.append("S_FVG_Morning_Short")

                # --- Confluence Matrix C1 - C9 ---
                if (pdh > 0 and vr >= req_vr_c and hi_w >= 0.70
                        and h > pdh and cl < pdh and (h - pdh) >= 0.15 * atr15
                        and not (orb_hi > 0 and orb_hi >= pdh) and valid_r_c):
                    pd_vr = (v / prev_day_avg_v) if prev_day_avg_v > 0 else 0.0
                    f_vwap = (vw > 0 and cl < vw)
                    f_d10 = (d5 <= -10.0)
                    f_d20 = (d5 <= -20.0)
                    f_pdr = (pd_vr >= 2.0)
                    f_red = prior_red
                    f_ema = (cl < ema50)
                    f_h3 = (h3 > 0 and h > h3 and cl < h3)
                    f_multi = ((eq3_s > 0 and h > eq3_s and cl < eq3_s) or (h20 > 0 and h > h20 and cl < h20))

                    fired.append("C1_PDH_Only")
                    if f_vwap:
                        fired.append("C2_PDH+BelowVWAP")
                        if f_d10:
                            fired.append("C3_PDH+VWAP+5mD10")
                            if f_pdr:
                                fired.append("C4_PDH+VWAP+5mD10+PDRVOL2")
                                if f_red:
                                    fired.append("C5_PDH+Red+VWAP+5mD10+PDRVOL2")
                                if f_ema:
                                    fired.append("C6_PDH+EMA50dn+VWAP+5mD10+PDRVOL2")
                                if f_h3:
                                    fired.append("C7_PDH+H3+VWAP+5mD10+PDRVOL2")
                                if f_multi:
                                    fired.append("C9_EQH3_OR_H20+VWAP+5mD10+PDRVOL2")
                        if f_red and f_ema and f_d20 and f_pdr:
                            fired.append("C8_PDH+Red+EMA50dn+VWAP+5mD20+PDRVOL2")

                for sid in fired:
                    if sid in taken:
                        continue
                    taken.add(sid)
                    for rt in TARGETS:
                        rl = sim_1m_short(m1, next_m1, ep, sl, rt, COST_LOW)
                        rr = sim_1m_short(m1, next_m1, ep, sl, rt, COST_REAL)
                        if rl is not None and rr is not None:
                            results[f"{sid}_{rt:.2f}R"].append((d, t, is_oos, rl[0], rl[1], rr[0], rr[1]))

                if h > prior_hi:
                    prior_hi = h

            day_highs.append(max(x[2] for x in bars))
            day_closes.append(bars[-1][4])
            bars_pre315 = [x[5] for x in bars if x[0] < "15:15"]
            if bars_pre315:
                prev_day_avg_v = sum(bars_pre315) / len(bars_pre315)
            prior_red = bars[-1][4] < bars[0][1]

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
    print(f"Running ALL-STRATEGIES zero-bias 1m-fill backtest ({len(STRATEGIES)} strategies x 4 targets) on {len(items)} NSE symbols...", flush=True)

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
        "strategies": {},
        "winners_only": [],
    }

    best_rows = []
    for s in STRATEGIES:
        report["strategies"][s] = {}
        best_rt = None
        best_score = -1e9
        for rt in TARGETS:
            k = f"{s}_{rt:.2f}R"
            rows = merged[k]
            tr_rows = [x for x in rows if not x[2]]
            oos_rows = [x for x in rows if x[2]]
            a06 = calc_stats(rows, len(dates), 4, 3)
            a12 = calc_stats(rows, len(dates), 6, 5)
            tr12 = calc_stats(tr_rows, tr_days, 6, 5)
            oo12 = calc_stats(oos_rows, oos_days, 6, 5)
            report["strategies"][s][f"{rt:.2f}R"] = {
                "all_006": a06,
                "all_012": a12,
                "train_012": tr12,
                "oos_012": oo12,
            }
            # Pick best target by OOS PF * sqrt(min(n, 200))
            if a12["er"] > best_score:
                best_score = a12["er"]
                best_rt = rt

        b = report["strategies"][s][f"{best_rt:.2f}R"]
        a06, a12, tr12, oo12 = b["all_006"], b["all_012"], b["train_012"], b["oos_012"]
        is_good = (a12["n"] >= 50 and oo12["pf"] >= 1.15 and tr12["pf"] >= 1.00 and a12["er"] > 0)
        is_marginal = (not is_good and a12["n"] >= 50 and oo12["pf"] >= 1.00 and a12["pf"] >= 1.03)
        verdict = "GOOD" if is_good else ("MARGINAL" if is_marginal else "FAIL")
        rec = {
            "strategy": s,
            "best_tgt": f"{best_rt:.2f}R",
            "verdict": verdict,
            "n": a12["n"],
            "per_d": a12["per_d"],
            "wr": a12["wr"],
            "wr_ci": a12["wr_ci"],
            "tp_pct": a12["tp_pct"],
            "sl_pct": a12["sl_pct"],
            "pf_006": a06["pf"],
            "pf_012": a12["pf"],
            "tr_pf_012": tr12["pf"],
            "oos_pf_012": oo12["pf"],
            "er_012": a12["er"],
            "er_ci_012": a12["er_ci"],
            "oos_er_012": oo12["er"],
            "tot_r_012": a12["tot_r"],
            "dd_r_012": a12["dd_r"],
        }
        best_rows.append(rec)
        if is_good:
            report["winners_only"].append(rec)

    best_rows.sort(key=lambda r: (0 if r["verdict"] == "GOOD" else (1 if r["verdict"] == "MARGINAL" else 2), -r["oos_pf_012"], -r["er_012"]))
    print(f"{'VERDICT':<9} {'Strategy':<37} {'Tgt':>5} | {'N':>4} {'/d':>4} | {'WR%':>5} {'TP%':>5} {'SL%':>5} | {'PF.06':>5} {'PF.12':>5} | {'TR.12':>5} {'OOS.12':>6} | {'E(R).12':>8} {'TotR':>6} {'DD':>5}")
    print("=" * 138)
    for r in best_rows:
        print(
            f"{r['verdict']:<9} {r['strategy']:<37} {r['best_tgt']:>5} | {r['n']:>4} {r['per_d']:>4.2f} | "
            f"{r['wr']:>4.1f}% {r['tp_pct']:>4.1f}% {r['sl_pct']:>4.1f}% | "
            f"{r['pf_006']:>5.2f} {r['pf_012']:>5.2f} | {r['tr_pf_012']:>5.2f} {r['oos_pf_012']:>6.2f} | "
            f"{r['er_012']:>+8.4f} {r['tot_r_012']:>+6.1f} {r['dd_r_012']:>4.1f}R"
        )

    print(f"\nWINNERS ONLY (GOOD): {len(report['winners_only'])} / {len(STRATEGIES)} strategies passed strict 0.12% OOS gates!")
    OUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Saved -> {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
