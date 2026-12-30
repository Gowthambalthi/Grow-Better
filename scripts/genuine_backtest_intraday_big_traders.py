"""Zero-Bias Intraday & Scalping Big-Trader / Quant Desk Backtest (995 NSE x 579 Sessions).

Tests 6 institutional / Market-Wizard intraday & scalping concepts after REALISTIC 0.12%
round-trip cost (charges + slippage), next-1m-bar OPEN entry, 1m SL-first exits:

1. **Connors-style 15m RSI(2) Extreme Mean Reversion** (SHORT & LONG)
   - `15m_RSI2_S_ge95_SD15`, `15m_RSI2_S_ge98_SD15`, `15m_RSI2_L_le5_SD15`
2. **5m Scalping RSI(2) >= 98 + Wick >= 60% + RVOL >= 2.5x** (SHORT scalp to 1.0R / VWAP)
   - `5m_Scalp_RSI2_98_W60_RV25_S`
3. **Institutional 3-Green-Bar Volume Climax Exhaustion** (Raschke / SSRN)
   - `15m_Climax_3G_RV25_W50_S`, `15m_Climax_3G_RV30_W60_S`
4. **Opening Drive Overextension Fade (09:15-09:45)**
   - `15m_OpenDrive_Fade_25pct_S`, `15m_OpenDrive_Fade_35pct_S`
5. **Gap-Up Fade After Red First-15m Bar (09:30)**
   - `15m_GapUp2_Red15_S`, `15m_GapUp3_Red15_S`
6. **JFE / SSRN Market Intraday Momentum (Gao et al. 2018: 14:45 -> 15:15)**
   - `15m_LastHour_Mom_Up2_L`, `15m_LastHour_Mom_Dn2_S`

Split: Train < 2025-10-01 (329d) vs OOS Holdout >= 2025-10-01 (250d).
Strict Winner Gate: n >= 80, BOTH Train PF >= 1.10 AND OOS PF >= 1.10 at 0.12% cost!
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
OUT_PATH = ROOT / "data" / "genuine_backtest_intraday_big_traders.json"

SPLIT_DATE = "2025-10-01"
COST_LOW = 0.0006
COST_REAL = 0.0012

STRATS = [
    ("15m_RSI2_S_ge95_SD15", 1.25),
    ("15m_RSI2_S_ge98_SD15", 1.25),
    ("15m_RSI2_L_le5_SD15", 1.25),
    ("5m_Scalp_RSI2_98_W60_RV25_S", 1.00),
    ("15m_Climax_3G_RV25_W50_S", 1.50),
    ("15m_Climax_3G_RV30_W60_S", 1.50),
    ("15m_OpenDrive_Fade_25pct_S", 1.50),
    ("15m_OpenDrive_Fade_35pct_S", 1.50),
    ("15m_GapUp2_Red15_S", 1.50),
    ("15m_GapUp3_Red15_S", 1.50),
    ("15m_LastHour_Mom_Up2_L", 0.0),
    ("15m_LastHour_Mom_Dn2_S", 0.0),
]


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n == 0:
        return [0.0, 0.0]
    p = wins / n
    d = 1.0 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / d
    return [round(max(0.0, c - h) * 100.0, 1), round(min(1.0, c + h) * 100.0, 1)]


def rsi2_update(ag, al, diff, count):
    g = diff if diff > 0 else 0.0
    l = -diff if diff < 0 else 0.0
    if count <= 2:
        ag += g / 2.0
        al += l / 2.0
    else:
        ag = (ag + g) / 2.0
        al = (al + l) / 2.0
    val = 100.0 if al == 0 else (100.0 - 100.0 / (1.0 + ag / al))
    return ag, al, val


def sim_1m(m1, start_idx, side, ep, sl, r_tgt, cost, exit_time="15:15"):
    risk = (sl - ep) if side == "SHORT" else (ep - sl)
    if risk <= 0 or ep <= 0 or start_idx >= len(m1):
        return None
    tgt = ((ep - max(r_tgt * risk, ep * 0.004)) if side == "SHORT" else (ep + max(r_tgt * risk, ep * 0.004))) if r_tgt > 0 else None
    ex_px = m1[-1][4]
    out = "EOD"
    for j in range(start_idx, len(m1)):
        tm, _, h, l, c = m1[j]
        if side == "SHORT":
            if h >= sl: ex_px = sl; out = "SL"; break
            if tgt is not None and l <= tgt: ex_px = tgt; out = "TP"; break
        else:
            if l <= sl: ex_px = sl; out = "SL"; break
            if tgt is not None and h >= tgt: ex_px = tgt; out = "TP"; break
        if tm >= exit_time:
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


def _worker(args):
    chunk, split_date = args
    results = {name: [] for name, _ in STRATS}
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
        if len(candles) < 1000:
            continue

        day_1m_15, day_15m = _build_tf(candles, 15)
        if not day_1m_15:
            continue
        syms_ok += 1
        s_dates = sorted(day_15m.keys())
        for d in s_dates:
            dates_seen.add(d)

        # --- 15m strategies ---
        vol_buf, tr_buf = [], []
        atr15 = None
        prev_c_15 = None
        ag = al = 0.0
        rc = 0
        prev_day_c = 0.0

        for d in s_dates:
            bars = day_15m[d]
            m1 = day_1m_15[d]
            if len(bars) < 8:
                continue
            is_oos = (d >= split_date)
            taken = set()
            cpv = cp2v = cv = 0.0
            o_day = bars[0][1]
            gap_pct = ((o_day - prev_day_c) / prev_day_c * 100.0) if prev_day_c > 0 else 0.0
            green_streak = 0
            ret_first30 = None

            for idx, (t, o, h, l, cl, v, end_m1) in enumerate(bars):
                tp = (h + l + cl) / 3.0
                cpv += tp * v
                cp2v += (tp * tp) * v
                cv += v
                vw = (cpv / cv) if cv > 0 else 0.0
                vw_sd = math.sqrt(max(0.0, (cp2v / cv) - vw * vw)) if cv > 0 else 0.0

                tr = (h - l) if prev_c_15 is None else max(h - l, abs(h - prev_c_15), abs(l - prev_c_15))
                if atr15 is None:
                    tr_buf.append(tr)
                    if len(tr_buf) == 14: atr15 = sum(tr_buf) / 14.0
                else:
                    atr15 = (atr15 * 13.0 + tr) / 14.0

                rsi2 = 50.0
                if prev_c_15 is not None:
                    rc += 1
                    ag, al, rsi2 = rsi2_update(ag, al, cl - prev_c_15, rc)
                prev_c_15 = cl

                v20 = (sum(vol_buf[-20:]) / 20.0) if len(vol_buf) >= 20 else 0.0
                vol_buf.append(v)
                vr = (v / v20) if v20 > 0 else 0.0

                if t == "09:30" and o_day > 0:
                    ret_first30 = (cl - o_day) / o_day * 100.0

                next_m1 = end_m1 + 1
                rng = h - l
                hi_w = ((h - max(o, cl)) / rng) if rng > 0 else 0.0
                prev_gs = green_streak
                green_streak = (green_streak + 1) if cl > o else 0

                if atr15 is None or atr15 <= 0 or next_m1 >= len(m1) or vr <= 0 or vr > 20.0:
                    continue
                ep = m1[next_m1][1]
                if ep <= 0:
                    continue

                def emit(name, side, sl_px, r_tgt):
                    if name in taken:
                        return
                    rp = ((sl_px - ep) / ep) if side == "SHORT" else ((ep - sl_px) / ep)
                    if not (0.004 <= rp <= 0.045):
                        return
                    taken.add(name)
                    rl = sim_1m(m1, next_m1, side, ep, sl_px, r_tgt, COST_LOW)
                    rr = sim_1m(m1, next_m1, side, ep, sl_px, r_tgt, COST_REAL)
                    if rl and rr:
                        results[name].append((d, is_oos, rl[0], rl[1], rr[0], rr[1]))

                # 1. Connors 15m RSI(2) extreme + VWAP +/- 1.5 sigma
                if "09:45" <= t <= "13:30" and vw_sd > 0:
                    if rsi2 >= 95.0 and h >= vw + 1.5 * vw_sd:
                        emit("15m_RSI2_S_ge95_SD15", "SHORT", h + 0.5 * atr15, 1.25)
                    if rsi2 >= 98.0 and h >= vw + 1.5 * vw_sd:
                        emit("15m_RSI2_S_ge98_SD15", "SHORT", h + 0.5 * atr15, 1.25)
                    if rsi2 <= 5.0 and l <= vw - 1.5 * vw_sd:
                        emit("15m_RSI2_L_le5_SD15", "LONG", l - 0.5 * atr15, 1.25)

                # 3. Climax 3+ green bars + RVOL spike + upper wick exhaustion
                if "09:45" <= t <= "13:00" and prev_gs >= 2:
                    if vr >= 2.5 and hi_w >= 0.50:
                        emit("15m_Climax_3G_RV25_W50_S", "SHORT", h + 0.5 * atr15, 1.50)
                    if vr >= 3.0 and hi_w >= 0.60:
                        emit("15m_Climax_3G_RV30_W60_S", "SHORT", h + 0.5 * atr15, 1.50)

                # 4. Opening Drive Fade (09:30 or 09:45 red bar after strong surge from open)
                if t in ("09:30", "09:45") and cl < o and vr >= 1.5 and o_day > 0:
                    surge = (h - o_day) / o_day * 100.0
                    if surge >= 2.5:
                        emit("15m_OpenDrive_Fade_25pct_S", "SHORT", h + 0.5 * atr15, 1.50)
                    if surge >= 3.5:
                        emit("15m_OpenDrive_Fade_35pct_S", "SHORT", h + 0.5 * atr15, 1.50)

                # 5. Gap-Up Fade after Red First-15m bar (enter at 09:30 open)
                if t == "09:15" and cl < o and gap_pct >= 2.0:
                    emit("15m_GapUp2_Red15_S", "SHORT", h + 0.5 * atr15, 1.50)
                    if gap_pct >= 3.0:
                        emit("15m_GapUp3_Red15_S", "SHORT", h + 0.5 * atr15, 1.50)

                # 6. JFE/SSRN Last-Hour Intraday Momentum (14:45 -> 15:15)
                if t == "14:30" and ret_first30 is not None:
                    if ret_first30 >= 2.0:
                        emit("15m_LastHour_Mom_Up2_L", "LONG", ep * 0.985, 0.0)
                    elif ret_first30 <= -2.0:
                        emit("15m_LastHour_Mom_Dn2_S", "SHORT", ep * 1.015, 0.0)

            prev_day_c = bars[-1][4]

        # --- 2. 5m Scalping RSI(2) >= 98 + Wick >= 60% + RVOL >= 2.5x ---
        day_1m_5, day_5m = _build_tf(candles, 5)
        vol5, tr5 = [], []
        atr5 = None
        pc5 = None
        ag5 = al5 = 0.0
        rc5 = 0
        for d in sorted(day_5m.keys()):
            bars = day_5m[d]
            m1 = day_1m_5[d]
            is_oos = (d >= split_date)
            taken5 = False
            for idx, (t, o, h, l, cl, v, end_m1) in enumerate(bars):
                tr = (h - l) if pc5 is None else max(h - l, abs(h - pc5), abs(l - pc5))
                if atr5 is None:
                    tr5.append(tr)
                    if len(tr5) == 14: atr5 = sum(tr5) / 14.0
                else:
                    atr5 = (atr5 * 13.0 + tr) / 14.0
                r2 = 50.0
                if pc5 is not None:
                    rc5 += 1
                    ag5, al5, r2 = rsi2_update(ag5, al5, cl - pc5, rc5)
                pc5 = cl
                v20 = (sum(vol5[-20:]) / 20.0) if len(vol5) >= 20 else 0.0
                vol5.append(v)
                vr = (v / v20) if v20 > 0 else 0.0
                next_m1 = end_m1 + 1
                rng = h - l
                hi_w = ((h - max(o, cl)) / rng) if rng > 0 else 0.0
                if (not taken5 and "09:30" <= t <= "13:30" and atr5 and atr5 > 0 and next_m1 < len(m1)
                        and 2.5 <= vr <= 20.0 and r2 >= 98.0 and hi_w >= 0.60):
                    ep = m1[next_m1][1]
                    sl = h + 0.5 * atr5
                    if ep > 0 and 0.004 <= (sl - ep) / ep <= 0.03:
                        rl = sim_1m(m1, next_m1, "SHORT", ep, sl, 1.0, COST_LOW)
                        rr = sim_1m(m1, next_m1, "SHORT", ep, sl, 1.0, COST_REAL)
                        if rl and rr:
                            results["5m_Scalp_RSI2_98_W60_RV25_S"].append((d, is_oos, rl[0], rl[1], rr[0], rr[1]))
                            taken5 = True

    return syms_ok, sorted(dates_seen), results


def stats(rows, sessions, r_idx, out_idx):
    n = len(rows)
    if not n:
        return {"n": 0, "per_d": 0.0, "wr": 0.0, "wr_ci": [0, 0], "pf": 0.0, "er": 0.0, "tot_r": 0.0, "dd_r": 0.0}
    rs = [x[r_idx] for x in rows]
    w = sum(1 for r in rs if r > 0)
    gp = sum(r for r in rs if r > 0)
    gl = abs(sum(r for r in rs if r <= 0))
    eq = peak = dd = 0.0
    for x in sorted(rows, key=lambda z: z[0]):
        eq += x[r_idx]
        if eq > peak: peak = eq
        if peak - eq > dd: dd = peak - eq
    return {
        "n": n,
        "per_d": round(n / max(1, sessions), 2),
        "wr": round(w / n * 100.0, 1),
        "wr_ci": wilson_ci(w, n),
        "pf": round(gp / gl, 2) if gl > 0 else 99.0,
        "er": round(sum(rs) / n, 4),
        "tot_r": round(sum(rs), 2),
        "dd_r": round(dd, 2),
    }


def main():
    uni = orjson.loads(UNIVERSE_PATH.read_bytes())
    syms = [u["symbol"] if isinstance(u, dict) else str(u) for u in (uni.get("stocks") or uni if isinstance(uni, dict) else uni)]
    items = [s for s in syms if (DIR_1M / f"{s}.json").exists()]
    nw = max(2, min(8, os.cpu_count() or 4))
    chunks = [items[i::nw] for i in range(nw)]
    print(f"Running 12 INTRADAY & SCALPING BIG-TRADER strategies on {len(items)} NSE symbols...", flush=True)

    merged = {name: [] for name, _ in STRATS}
    all_dates = set()
    total_syms = 0
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for ok, dl, part in ex.map(_worker, [(ch, SPLIT_DATE) for ch in chunks]):
            total_syms += ok
            all_dates.update(dl)
            for k, v in part.items():
                merged[k].extend(v)

    dates = sorted(all_dates)
    tr_d = sum(1 for d in dates if d < SPLIT_DATE)
    oo_d = sum(1 for d in dates if d >= SPLIT_DATE)
    print(f"Done! {total_syms} symbols | {len(dates)} sessions ({dates[0]} -> {dates[-1]}) | Train={tr_d}d | OOS={oo_d}d\n", flush=True)

    out = {"symbols": total_syms, "sessions": len(dates), "from": dates[0], "to": dates[-1], "split_date": SPLIT_DATE, "results": {}}
    print(f"{'VERDICT':<8} {'Strategy':<30} | {'N':>5} {'/d':>5} | {'WR%':>5} | {'PF.06':>5} {'PF.12':>5} | {'TR.12':>5} {'OOS.12':>6} | {'E(R).12':>8} {'TotR':>7} {'DD':>6}")
    print("=" * 116)
    rows_print = []
    for name, _ in STRATS:
        rows = merged[name]
        tr_r = [x for x in rows if not x[1]]
        oo_r = [x for x in rows if x[1]]
        a06 = stats(rows, len(dates), 3, 2)
        a12 = stats(rows, len(dates), 5, 4)
        tr12 = stats(tr_r, tr_d, 5, 4)
        oo12 = stats(oo_r, oo_d, 5, 4)
        ok = (a12["n"] >= 80 and tr12["pf"] >= 1.10 and oo12["pf"] >= 1.10)
        verd = "WINNER" if ok else "FAIL"
        out["results"][name] = {"verdict": verd, "all_006": a06, "all_012": a12, "train_012": tr12, "oos_012": oo12}
        rows_print.append((0 if ok else 1, -min(tr12["pf"], oo12["pf"]), verd, name, a06, a12, tr12, oo12))

    rows_print.sort()
    for _, _, verd, name, a06, a12, tr12, oo12 in rows_print:
        print(
            f"{verd:<8} {name:<30} | {a12['n']:>5} {a12['per_d']:>5.2f} | {a12['wr']:>4.1f}% | "
            f"{a06['pf']:>5.2f} {a12['pf']:>5.2f} | {tr12['pf']:>5.2f} {oo12['pf']:>6.2f} | "
            f"{a12['er']:>+8.4f} {a12['tot_r']:>+7.1f} {a12['dd_r']:>5.1f}R"
        )
    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nSaved -> {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
