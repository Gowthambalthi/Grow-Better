"""704-session (2.85-year) x 1,031 NSE stocks backtest of 6 popular Liquidity Sweeps we haven't tested yet:

1. PWH_Sweep_SHORT_15R      — Previous Week High sweep (major weekly institutional liquidity pool)
2. PMH_Sweep_SHORT_15R      — Previous Month High sweep (major monthly swing liquidity pool)
3. RoundNum_Sweep_SHORT_15R — Psychological Round Number sweep (Osler NY Fed stop-clustering)
4. ORB15_Sweep_SHORT_15R    — Standalone 15m Opening Range High sweep (no PDH requirement)
5. InsideDay_Sweep_SHORT_15R— Yesterday was an Inside Day (coiled range), fake break above PDH fails
6. IntraTLQ_Sweep_SHORT_15R — 3 descending intraday 15m highs swept & rejected

Train (< 2026-01-01) vs OOS (>= 2026-01-01)
Reports both MIS_COST (0.06%) and STRESS_COST (0.14% round-trip w/ slippage).
R = Net PnL / Initial Cash Risk.
"""

import concurrent.futures as cf
import datetime
import glob
import json
import math
import os
import time
import warnings
from collections import defaultdict

warnings.filterwarnings("ignore")

MIS_COST = 0.0006
STRESS_COST = 0.0014
SPLIT_DATE = "2026-01-01"
CAPITAL_RISK = 1000.0
OUT_PATH = "data/popular_sweeps_704d_report.json"

STRATS = [
    "PWH_Sweep_SHORT_15R",
    "PMH_Sweep_SHORT_15R",
    "RoundNum_Sweep_SHORT_15R",
    "ORB15_Sweep_SHORT_15R",
    "InsideDay_Sweep_SHORT_15R",
    "IntraTLQ_Sweep_SHORT_15R",
]


def _round_step(price: float) -> float:
    if price < 100:
        return 10.0
    if price < 500:
        return 50.0
    if price < 2000:
        return 100.0
    if price < 5000:
        return 500.0
    return 1000.0


def _process_symbol(fp: str):
    sym = os.path.splitext(os.path.basename(fp))[0]
    try:
        with open(fp, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except Exception:
        return [], {}
    bars1m = (raw.get("candles") or raw.get("bars")) if isinstance(raw, dict) else raw
    if not bars1m or len(bars1m) < 5000:
        return [], {}

    days = defaultdict(dict)
    for b in bars1m:
        dt = b[0]
        if not isinstance(dt, str) or len(dt) < 16:
            continue
        t = dt[11:16]
        if t < "09:15" or t > "15:25":
            continue
        d = dt[:10]
        tot = int(t[:2]) * 60 + int(t[3:5])
        b0 = tot - ((tot - 555) % 15)
        bl = f"{b0 // 60:02d}:{b0 % 60:02d}"
        o, h, l, c, v = float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5])
        dm = days[d]
        bk = dm.get(bl)
        if bk is None:
            dm[bl] = [o, h, l, c, v]
        else:
            if h > bk[1]:
                bk[1] = h
            if l < bk[2]:
                bk[2] = l
            bk[3] = c
            bk[4] += v

    sd = sorted(days.keys())
    if len(sd) < 30:
        return [], {}

    d_op, d_hi, d_lo, d_cl = {}, {}, {}, {}
    day_oc = {}
    wk_hi = defaultdict(float)
    mo_hi = defaultdict(float)
    valid_sd = []
    for d in sd:
        dm = days[d]
        ks = sorted(dm.keys())
        if len(ks) < 5:
            continue
        op = dm[ks[0]][0]
        hi = max(dm[k][1] for k in ks)
        lo = min(dm[k][2] for k in ks)
        cl = dm[ks[-1]][3]
        d_op[d], d_hi[d], d_lo[d], d_cl[d] = op, hi, lo, cl
        if op > 0:
            day_oc[d] = 1 if cl > op else 0
        iso_yr, iso_wk, _ = datetime.date.fromisoformat(d).isocalendar()
        wk_hi[(iso_yr, iso_wk)] = max(wk_hi[(iso_yr, iso_wk)], hi)
        mo_hi[d[:7]] = max(mo_hi[d[:7]], hi)
        valid_sd.append(d)

    if len(valid_sd) < 30:
        return [], {}

    # Ordered list of weeks/months to look up strictly PREVIOUS week/month high
    wks = sorted(wk_hi.keys())
    wk_prev = {wks[i]: wk_hi[wks[i - 1]] for i in range(1, len(wks))}
    mos = sorted(mo_hi.keys())
    mo_prev = {mos[i]: mo_hi[mos[i - 1]] for i in range(1, len(mos))}

    trades = []
    prev_c = None
    atr = None
    trb = []
    vb = []

    def sim15(bs, idx, ep, sl, tgt):
        risk = sl - ep
        if risk <= 0 or ep <= 0:
            return None
        ex = bs[-1][4]
        out = "EOD"
        for j in range(idx + 1, len(bs)):
            _, _, h2, l2, c2, _ = bs[j]
            if h2 >= sl:
                ex = sl
                out = "SL"
                break
            if l2 <= tgt:
                ex = tgt
                out = "TP"
                break
        gross = (ep - ex) / ep
        return out, ((gross - MIS_COST) * ep) / risk, ((gross - STRESS_COST) * ep) / risk

    for di, d in enumerate(valid_sd):
        dm = days[d]
        ks = sorted(dm.keys())
        bs = [(k, *dm[k]) for k in ks]
        pdh = d_hi[valid_sd[di - 1]] if di >= 1 else 0.0
        pdc = d_cl[valid_sd[di - 1]] if di >= 1 else 0.0
        pd_ret = ((pdc - d_cl[valid_sd[di - 2]]) / d_cl[valid_sd[di - 2]] * 100.0) if di >= 2 and d_cl[valid_sd[di - 2]] > 0 else 0.0
        iso_yr, iso_wk, _ = datetime.date.fromisoformat(d).isocalendar()
        pwh = wk_prev.get((iso_yr, iso_wk), 0.0)
        pmh = mo_prev.get(d[:7], 0.0)
        is_inside = (di >= 2 and d_hi[valid_sd[di - 1]] < d_hi[valid_sd[di - 2]] and d_lo[valid_sd[di - 1]] > d_lo[valid_sd[di - 2]])
        orb_hi = bs[0][2] if bs[0][0] == "09:15" else 0.0

        prior_hi = 0.0
        taken = set()

        for idx, (t, o, h, l, c, v) in enumerate(bs):
            tr = (h - l) if prev_c is None else max(h - l, abs(h - prev_c), abs(l - prev_c))
            if atr is None:
                trb.append(tr)
                if len(trb) == 14:
                    atr = sum(trb) / 14.0
            else:
                atr = (atr * 13.0 + tr) / 14.0
            prev_c = c
            vr = (v / (sum(vb[-20:]) / len(vb[-20:]))) if len(vb) >= 20 and sum(vb[-20:]) > 0 else 0.0
            vb.append(v)

            if di >= 10 and atr and atr > 0 and 2.0 <= vr <= 20.0 and pd_ret <= 1.5 and "09:30" <= t <= "11:30":
                rng = h - l
                hi_w = ((h - max(o, c)) / rng) if rng > 0 else 0.0

                def emit(nm, lvl):
                    if nm in taken or lvl <= 0:
                        return
                    sl = h + 0.5 * atr
                    rp = (sl - c) / c if c > 0 else 0.0
                    if sl <= c or not (0.005 <= rp <= 0.035):
                        return
                    tgt = c - max(1.5 * (sl - c), c * 0.008)
                    res = sim15(bs, idx, c, sl, tgt)
                    if res is None:
                        return
                    out, rn, rs = res
                    trades.append((nm, d, t, sym, out, rn, rs))
                    taken.add(nm)

                if hi_w >= 0.65:
                    # 1. Previous Week High sweep
                    if pwh > 0 and prior_hi < pwh and h > pwh and c < pwh and (h - pwh) >= 0.15 * atr:
                        emit("PWH_Sweep_SHORT_15R", pwh)

                    # 2. Previous Month High sweep
                    if pmh > 0 and prior_hi < pmh and h > pmh and c < pmh and (h - pmh) >= 0.15 * atr:
                        emit("PMH_Sweep_SHORT_15R", pmh)

                    # 3. Psychological Round Number sweep (Osler NY Fed)
                    step = _round_step(c)
                    rn_lvl = math.ceil(o / step) * step
                    if rn_lvl > 0 and prior_hi < rn_lvl and h > rn_lvl and c < rn_lvl and (h - rn_lvl) >= 0.15 * atr:
                        emit("RoundNum_Sweep_SHORT_15R", rn_lvl)

                    # 4. Standalone 15m ORB High sweep (no PDH requirement)
                    if orb_hi > 0 and t >= "09:45" and prior_hi <= orb_hi and h > orb_hi and c < orb_hi and (h - orb_hi) >= 0.15 * atr:
                        emit("ORB15_Sweep_SHORT_15R", orb_hi)

                    # 5. Inside-Day Fake Breakout above PDH
                    if is_inside and pdh > 0 and prior_hi < pdh and h > pdh and c < pdh and (h - pdh) >= 0.15 * atr:
                        emit("InsideDay_Sweep_SHORT_15R", pdh)

                    # 6. Intraday 15m Descending Trendline sweep (3 prior 15m bars stepping down)
                    if idx >= 3:
                        h1, h2, h3 = bs[idx - 1][2], bs[idx - 2][2], bs[idx - 3][2]
                        if h3 > h2 > h1 and h > h1 and c < h1 and (h - h1) >= 0.15 * atr:
                            emit("IntraTLQ_Sweep_SHORT_15R", h1)

            if h > prior_hi:
                prior_hi = h

    return trades, day_oc


def wilson_ci(w, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = w / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / d
    return (max(0, c - h) * 100, min(1, c + h) * 100)


def stats(trs, days, idx_r=5):
    n = len(trs)
    if n == 0:
        return {"n": 0, "per_d": 0.0, "wr": 0.0, "ci": [0, 0], "tp": 0, "sl": 0, "pf": 0.0, "tot_r": 0.0, "pnl": 0, "dd": 0.0}
    w = sum(1 for x in trs if x[idx_r] > 0)
    tp = sum(1 for x in trs if x[4] == "TP")
    sl = sum(1 for x in trs if x[4] == "SL")
    wl, wh = wilson_ci(w, n)
    gp = sum(x[idx_r] for x in trs if x[idx_r] > 0)
    gl = abs(sum(x[idx_r] for x in trs if x[idx_r] <= 0))
    pf = gp / gl if gl > 0 else 99.0
    tot = sum(x[idx_r] for x in trs)
    eq = pk = dd = 0.0
    for x in sorted(trs, key=lambda z: (z[1], z[2])):
        eq += x[idx_r]
        pk = max(pk, eq)
        dd = max(dd, pk - eq)
    return {
        "n": n, "per_d": round(n / max(1, days), 2),
        "wr": round(w / n * 100.0, 1), "ci": [round(wl, 1), round(wh, 1)],
        "tp": tp, "sl": sl, "pf": round(pf, 2),
        "tot_r": round(tot, 2), "pnl": round(tot * CAPITAL_RISK), "dd": round(dd, 1),
    }


def main():
    t0 = time.time()
    files = sorted(glob.glob("data/ohlcv_1m_full/*.json"))
    print(f"Scanning {len(files)} symbols in data/ohlcv_1m_full/ with 6 workers...")
    all_trades = []
    b_up = defaultdict(int)
    b_tot = defaultdict(int)
    done = 0
    with cf.ProcessPoolExecutor(max_workers=6) as ex:
        for trs, doc in ex.map(_process_symbol, files, chunksize=8):
            all_trades.extend(trs)
            for d, u in doc.items():
                b_tot[d] += 1
                b_up[d] += u
            done += 1
            if done % 250 == 0:
                print(f"  progress: {done}/{len(files)} ({time.time()-t0:.0f}s)")

    dates = sorted(b_tot.keys())
    tr_d = sum(1 for d in dates if d < SPLIT_DATE)
    oo_d = sum(1 for d in dates if d >= SPLIT_DATE)
    br_map = {d: (b_up[d] / b_tot[d] * 100.0) if b_tot[d] >= 100 else 50.0 for d in dates}
    print(f"DONE in {time.time()-t0:.1f}s | {len(dates)} sessions ({dates[0]} -> {dates[-1]}) | Train={tr_d}d | OOS={oo_d}d | Raw={len(all_trades)}")

    report = {"sessions": len(dates), "from": dates[0], "to": dates[-1], "strategies": {}}
    print("\n" + "=" * 124)
    print(f"{'POPULAR SWEEP (704d)':26s} | {'n (/d)':10s} | {'WR% [CI]':17s} | {'TP/SL':8s} | {'PF.06':5s} | {'PF.14':5s} | {'TR':4s} | {'OOS':4s} | {'TotR':7s} | {'DD'}")
    print("-" * 124)
    for nm in STRATS:
        trs = [x for x in all_trades if x[0] == nm and br_map.get(x[1], 50.0) <= 55.0]
        sa = stats(trs, len(dates), 5)
        ss = stats(trs, len(dates), 6)
        st = stats([x for x in trs if x[1] < SPLIT_DATE], tr_d, 5)
        so = stats([x for x in trs if x[1] >= SPLIT_DATE], oo_d, 5)
        report["strategies"][nm] = {"all_06": sa, "all_14": ss, "train": st, "oos": so}
        print(
            f"{nm:26s} | {sa['n']:4d}({sa['per_d']:.2f}) | {sa['wr']:4.1f}% [{sa['ci'][0]:4.1f},{sa['ci'][1]:4.1f}] | "
            f"{sa['tp']:3d}/{sa['sl']:3d}  | {sa['pf']:5.2f} | {ss['pf']:5.2f} | {st['pf']:4.2f} | {so['pf']:4.2f} | "
            f"{sa['tot_r']:+7.1f} | {sa['dd']:5.1f}R"
        )
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
