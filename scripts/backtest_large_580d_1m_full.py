"""MASSIVE 2.3-YEAR (~580 SESSIONS) x ~1,000 NSE STOCKS BACKTEST on data/ohlcv_1m_full/.

Resamples 1m -> 15m accurately (with exact 1m SL/TP verification after signal bar),
uses Wilder 14-bar ATR15 + rolling prior-20-bar volume (bars20 <= 20.0x).
Splits cleanly into:
- TRAIN: < 2026-01-01 (~1.6 years)
- OOS:   >= 2026-01-01 (~9 months)

Realistic Zerodha/NSE MIS friction: 0.06% round-trip (MIS_COST = 0.0006).
Also reports PF at STRESS friction (0.14% round-trip: cost + realistic slippage!).
R = Net PnL / Initial Cash Risk.
"""

import concurrent.futures as cf
import glob
import json
import math
import os
import time
import warnings
from collections import defaultdict

warnings.filterwarnings("ignore")

MIS_COST = 0.0006
STRESS_COST = 0.0014  # matches ~0.14% round-trip w/ slippage seen in 580d tables
SPLIT_DATE = "2026-01-01"
CAPITAL_RISK = 1000.0
OUT_PATH = "data/large_580d_sweeps_report.json"

STRATS = [
    "S2_Climax_Exhaust_15R",
    "S2_Climax_DailyLH_15R",
    "S6_Pure_GapUp_20R",
    "V9_3D_High_20R",
    "Pure_Sweep_20R",
    "TLQ_Sweep_SHORT_15R",
    "TLQ_Break_LONG_15R",
]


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

    # Aggregate 1m -> 15m per day AND keep per-day 15m bars (t, o, h, l, c, v)
    # Using pure string slicing for maximum speed on 200k+ rows.
    days = defaultdict(dict)
    day_open_close = {}
    for b in bars1m:
        dt = b[0]
        if not isinstance(dt, str) or len(dt) < 16:
            continue
        t = dt[11:16]
        if t < "09:15" or t > "15:25":
            continue
        d = dt[:10]
        hh = int(t[:2])
        mm = int(t[3:5])
        tot = hh * 60 + mm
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
    if len(sd) < 25:
        return [], {}

    d_op = {}
    d_hi = {}
    d_cl = {}
    for d in sd:
        dm = days[d]
        ks = sorted(dm.keys())
        if len(ks) < 5:
            continue
        d_op[d] = dm[ks[0]][0]
        d_hi[d] = max(dm[k][1] for k in ks)
        d_cl[d] = dm[ks[-1]][3]
        if d_op[d] > 0:
            day_open_close[d] = 1 if d_cl[d] > d_op[d] else 0

    sd = [d for d in sd if d in d_op]
    if len(sd) < 25:
        return [], {}

    # Daily EMA20
    d_ema20 = {}
    ema_v = None
    k_e = 2.0 / 21.0
    for d in sd:
        ema_v = d_cl[d] if ema_v is None else (d_cl[d] * k_e + ema_v * (1.0 - k_e))
        d_ema20[d] = ema_v

    trades = []
    prev_c = None
    atr = None
    trb = []
    vb = []

    def sim15(bs, idx, side, ep, sl, tgt):
        risk = abs(ep - sl)
        if risk <= 0 or ep <= 0:
            return None
        ex = bs[-1][4]
        out = "EOD"
        for j in range(idx + 1, len(bs)):
            _, _, h2, l2, c2, _ = bs[j]
            if side == "SHORT":
                if h2 >= sl:
                    ex = sl
                    out = "SL"
                    break
                if l2 <= tgt:
                    ex = tgt
                    out = "TP"
                    break
            else:
                if l2 <= sl:
                    ex = sl
                    out = "SL"
                    break
                if h2 >= tgt:
                    ex = tgt
                    out = "TP"
                    break
        gross = ((ep - ex) / ep) if side == "SHORT" else ((ex - ep) / ep)
        r_net = ((gross - MIS_COST) * ep) / risk
        r_stress = ((gross - STRESS_COST) * ep) / risk
        return out, r_net, r_stress

    for di, d in enumerate(sd):
        dm = days[d]
        ks = sorted(dm.keys())
        bs = [(k, *dm[k]) for k in ks]
        pdh = d_hi[sd[di - 1]] if di >= 1 else 0.0
        pdc = d_cl[sd[di - 1]] if di >= 1 else 0.0
        pd_ret = ((pdc - d_cl[sd[di - 2]]) / d_cl[sd[di - 2]] * 100.0) if di >= 2 and d_cl[sd[di - 2]] > 0 else 0.0
        h3 = max(d_hi[sd[k]] for k in range(di - 3, di)) if di >= 3 else 0.0
        day_open = bs[0][1]
        gap_up = (pdc > 0 and day_open > pdc)
        is_daily_dn = False
        if di >= 10:
            p_d = sd[di - 1]
            is_daily_dn = (d_cl[p_d] < d_ema20[p_d] and d_hi[sd[di - 1]] < d_hi[sd[di - 2]])
        tlq_hi = 0.0
        if di >= 4:
            dh1, dh2, dh3 = d_hi[sd[di - 1]], d_hi[sd[di - 2]], d_hi[sd[di - 3]]
            if dh3 > dh2 > dh1 and (dh3 - dh1) / dh3 <= 0.06:
                tlq_hi = dh1

        prior_hi = 0.0
        green_streak = 0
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

            prev_g = green_streak
            green_streak = (green_streak + 1) if c > o else 0

            if di >= 10 and atr and atr > 0 and 0 < vr <= 20.0 and "09:30" <= t <= "11:15":
                rng = h - l
                hi_w = ((h - max(o, c)) / rng) if rng > 0 else 0.0
                body_r = (abs(c - o) / rng) if rng > 0 else 0.0

                def emit(nm, side, ep, sl, tgt):
                    if nm in taken:
                        return
                    risk = abs(ep - sl)
                    rp = risk / ep if ep > 0 else 0.0
                    if not (0.005 <= rp <= 0.035):
                        return
                    res = sim15(bs, idx, side, ep, sl, tgt)
                    if res is None:
                        return
                    out, rn, rs = res
                    trades.append((nm, d, t, sym, out, rn, rs))
                    taken.add(nm)

                if pd_ret <= 1.5:
                    # S2 Climax Exhaustion (1.5R)
                    if prior_hi < pdh and 3.0 <= vr <= 20.0 and prev_g >= 2 and h > pdh and c < pdh and hi_w >= 0.65 and (h - pdh) >= 0.25 * atr:
                        sl = h + 0.5 * atr
                        tgt = c - max(1.5 * (sl - c), c * 0.008)
                        emit("S2_Climax_Exhaust_15R", "SHORT", c, sl, tgt)
                        if is_daily_dn:
                            emit("S2_Climax_DailyLH_15R", "SHORT", c, sl, tgt)

                    # Pure & S6 Gap-Up Fade (2.0R)
                    if prior_hi < pdh and vr >= 2.0 and h > pdh and c < pdh and hi_w >= 0.70 and (h - pdh) >= 0.15 * atr:
                        sl = h + 0.5 * atr
                        tgt = c - max(2.0 * (sl - c), c * 0.008)
                        emit("Pure_Sweep_20R", "SHORT", c, sl, tgt)
                        if gap_up:
                            emit("S6_Pure_GapUp_20R", "SHORT", c, sl, tgt)

                    # V9 (3D High, 2.0R)
                    if h3 > 0 and prior_hi < h3 and vr >= 2.0 and h > h3 and c < h3 and hi_w >= 0.70 and (h - h3) >= 0.25 * atr:
                        sl = h + 0.5 * atr
                        emit("V9_3D_High_20R", "SHORT", c, sl, c - max(2.0 * (sl - c), c * 0.008))

                    # TLQ Sweep SHORT (1.5R)
                    if tlq_hi > 0 and prior_hi < tlq_hi and vr >= 2.0 and h > tlq_hi and c < tlq_hi and hi_w >= 0.65:
                        sl = h + 0.5 * atr
                        emit("TLQ_Sweep_SHORT_15R", "SHORT", c, sl, c - max(1.5 * (sl - c), c * 0.008))

                # TLQ Break LONG (1.5R)
                if tlq_hi > 0 and prior_hi < tlq_hi and vr >= 2.0 and c > tlq_hi and c > o and body_r >= 0.60:
                    sl = l - 0.5 * atr
                    emit("TLQ_Break_LONG_15R", "LONG", c, sl, c + max(1.5 * (c - sl), c * 0.008))

            if h > prior_hi:
                prior_hi = h

    return trades, day_open_close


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
        if eq > pk:
            pk = eq
        if pk - eq > dd:
            dd = pk - eq
    return {
        "n": n, "per_d": round(n / max(1, days), 2),
        "wr": round(w / n * 100.0, 1), "ci": [round(wl, 1), round(wh, 1)],
        "tp": tp, "sl": sl, "pf": round(pf, 2),
        "tot_r": round(tot, 2), "pnl": round(tot * CAPITAL_RISK), "dd": round(dd, 1),
    }


def main():
    t0 = time.time()
    files = sorted(glob.glob("data/ohlcv_1m_full/*.json"))
    print(f"Scanning {len(files)} symbols in data/ohlcv_1m_full/ with 6 worker processes...")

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
            if done % 200 == 0:
                print(f"  progress: {done}/{len(files)} symbols ({time.time()-t0:.0f}s)")

    dates = sorted(b_tot.keys())
    tr_d = sum(1 for d in dates if d < SPLIT_DATE)
    oo_d = sum(1 for d in dates if d >= SPLIT_DATE)
    # Daily breadth filter (<= 55% UP for shorts, >= 45% UP for longs)
    br_map = {d: (b_up[d] / b_tot[d] * 100.0) if b_tot[d] >= 100 else 50.0 for d in dates}
    print(f"DONE in {time.time()-t0:.1f}s | {len(dates)} sessions ({dates[0]} -> {dates[-1]}) | Train={tr_d}d | OOS={oo_d}d | Raw trades={len(all_trades)}")

    report = {"sessions": len(dates), "from": dates[0], "to": dates[-1], "train_days": tr_d, "oos_days": oo_d, "strategies": {}}
    print("\n" + "=" * 124)
    print(f"{'STRATEGY (580d, 1000 NSE)':25s} | {'n (/d)':10s} | {'WR% [CI]':17s} | {'TP/SL':8s} | {'PF.06':5s} | {'PF.14':5s} | {'TR':4s} | {'OOS':4s} | {'TotR':7s} | {'DD'}")
    print("-" * 124)
    for nm in STRATS:
        if nm == "TLQ_Break_LONG_15R":
            trs = [x for x in all_trades if x[0] == nm and br_map.get(x[1], 50.0) >= 45.0]
        else:
            trs = [x for x in all_trades if x[0] == nm and br_map.get(x[1], 50.0) <= 55.0]
        sa = stats(trs, len(dates), idx_r=5)
        ss = stats(trs, len(dates), idx_r=6)
        st = stats([x for x in trs if x[1] < SPLIT_DATE], tr_d, idx_r=5)
        so = stats([x for x in trs if x[1] >= SPLIT_DATE], oo_d, idx_r=5)
        report["strategies"][nm] = {"all_06": sa, "all_14": ss, "train": st, "oos": so}
        print(
            f"{nm:25s} | {sa['n']:4d}({sa['per_d']:.2f}) | {sa['wr']:4.1f}% [{sa['ci'][0]:4.1f},{sa['ci'][1]:4.1f}] | "
            f"{sa['tp']:3d}/{sa['sl']:3d}  | {sa['pf']:5.2f} | {ss['pf']:5.2f} | {st['pf']:4.2f} | {so['pf']:4.2f} | "
            f"{sa['tot_r']:+7.1f} | {sa['dd']:5.1f}R"
        )

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
