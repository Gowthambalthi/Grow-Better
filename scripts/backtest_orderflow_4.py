"""Genuine 1m-resolution Order Flow backtest (4 strategies) on Fyers 30D cache (220 F&O x 21 sessions).

Strategies:
1. OF1_CVD_Divergence_Short: New session/PDH high while CVD makes a lower high (passive seller absorption)
2. OF2_Absorption_Short: Huge volume spike (RVOL>=2.5x) near PDH/high with tiny body (<=30% range = absorbed)
3. OF3_Imbalance_Breakout_Long: 3 consecutive bullish imbalance bars (delta>=+40%) breaking ORB/PDH high
4. OF4_CVD_Flip_VWAP_Short: Sweep above PDH + session CVD flips < 0 + close < VWAP

Includes:
- First 10d vs Second 10d (OOS) split
- UP market days vs DOWN market days regime check
- Realistic MIS_COST = 0.0006 (0.06% round-trip)
- 95% Wilson CI on WR, PF, Total R, Max DD (R)
"""

import json
import math
import pickle
import warnings
from collections import defaultdict

warnings.filterwarnings("ignore")

MIS_COST = 0.0006
RISK = 1000.0
OUT_PATH = "data/orderflow_4_report.json"


def wci(w, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = w / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / d
    return (max(0, c - h) * 100, min(1, c + h) * 100)


def bar_delta(o, h, l, c, v):
    # Buy/sell volume proxy weighted by close location in bar range
    rng = h - l
    if rng <= 0:
        return v if c > o else (-v if c < o else 0.0)
    clv = (2.0 * c - h - l) / rng  # in [-1, +1]
    return clv * v


def sim_m1(m1, idx, side, ep, sl, tgt):
    risk = abs(ep - sl)
    if risk <= 0 or ep <= 0:
        return None
    ex = ep
    out = "EOD"
    for j in range(idx + 1, len(m1)):
        mt, _, mh, ml, mc, _ = m1[j]
        if mt > "15:25":
            break
        ex = mc
        if side == "LONG":
            if ml <= sl:
                ex = sl
                out = "SL"
                break
            if mh >= tgt:
                ex = tgt
                out = "TP"
                break
        else:
            if mh >= sl:
                ex = sl
                out = "SL"
                break
            if ml <= tgt:
                ex = tgt
                out = "TP"
                break
    gross = ((ex - ep) / ep) if side == "LONG" else ((ep - ex) / ep)
    net = gross - MIS_COST
    return out, (net * ep) / risk


def stats(trs):
    n = len(trs)
    if n == 0:
        return {"n": 0, "wr": 0.0, "ci": [0, 0], "tp": 0, "sl": 0, "pf": 0.0, "tot_r": 0.0, "pnl": 0, "dd": 0.0}
    w = sum(1 for x in trs if x["r"] > 0)
    tp = sum(1 for x in trs if x["out"] == "TP")
    sl = sum(1 for x in trs if x["out"] == "SL")
    wl, wh = wci(w, n)
    gp = sum(x["r"] for x in trs if x["r"] > 0)
    gl = abs(sum(x["r"] for x in trs if x["r"] <= 0))
    pf = gp / gl if gl > 0 else 99.0
    tot = sum(x["r"] for x in trs)
    eq = pk = dd = 0.0
    for x in sorted(trs, key=lambda z: (z["d"], z["t"])):
        eq += x["r"]
        if eq > pk:
            pk = eq
        if pk - eq > dd:
            dd = pk - eq
    return {
        "n": n, "wr": round(w / n * 100.0, 1), "ci": [round(wl, 1), round(wh, 1)],
        "tp": tp, "sl": sl, "pf": round(pf, 2),
        "tot_r": round(tot, 2), "pnl": round(tot * RISK), "dd": round(dd, 1),
    }


def main():
    with open("data/fyers_30d_1m_cache.pkl", "rb") as f:
        raw = pickle.load(f)

    data = {}
    all_dates = set()
    for sym, df in raw.items():
        if not hasattr(df, "index") or len(df) == 0:
            continue
        ds = df.index.strftime("%Y-%m-%d").to_numpy()
        ts = df.index.strftime("%H:%M").to_numpy()
        op, hi, lo, cl, vo = [df[c].to_numpy(float) for c in ("open", "high", "low", "close", "volume")]
        dm = defaultdict(list)
        for i in range(len(ds)):
            t = str(ts[i])
            if "09:15" <= t <= "15:25":
                d = str(ds[i])
                dm[d].append((t, float(op[i]), float(hi[i]), float(lo[i]), float(cl[i]), float(vo[i])))
                all_dates.add(d)
        data[sym] = dict(dm)

    dates = sorted(all_dates)
    day_ret = {}
    for d in dates:
        rs = [(dm[d][-1][4] - dm[d][0][1]) / dm[d][0][1] * 100.0 for dm in data.values() if d in dm and dm[d] and dm[d][0][1] > 0]
        day_ret[d] = sum(rs) / len(rs) if rs else 0.0

    names = [
        "OF1_CVD_Divergence_Short",
        "OF2_Absorption_Short",
        "OF3_Imbalance_Breakout_Long",
        "OF4_CVD_Flip_VWAP_Short",
    ]
    res = {k: [] for k in names}
    split_idx = len(dates) // 2

    def agg5(m1):
        b = {}
        for idx, (t, o, h, l, c, v) in enumerate(m1):
            tot = int(t[:2]) * 60 + int(t[3:5])
            if tot < 555 or tot >= 925:
                continue
            b0 = tot - ((tot - 555) % 5)
            bl = f"{b0 // 60:02d}:{b0 % 60:02d}"
            dlt = bar_delta(o, h, l, c, v)
            if bl not in b:
                b[bl] = [o, h, l, c, v, dlt, idx]
            else:
                bk = b[bl]
                bk[1] = max(bk[1], h)
                bk[2] = min(bk[2], l)
                bk[3] = c
                bk[4] += v
                bk[5] += dlt
                bk[6] = idx
        return [(k, *b[k]) for k in sorted(b.keys())]

    for sym, dm in data.items():
        sd = sorted(dm.keys())
        d_hi = {d: max(x[2] for x in dm[d]) for d in sd}
        vol5_buf = []
        for di, d in enumerate(sd):
            if di < 1:
                continue
            m1 = dm[d]
            b5 = agg5(m1)
            if len(b5) < 10:
                continue
            pdh = d_hi[sd[di - 1]]
            orb_hi = max(x[2] for x in m1 if x[0] < "09:30") if any(x[0] < "09:30" for x in m1) else 0.0
            cvd = 0.0
            cpv = cv = 0.0
            prev_cvd_at_hi = None
            sess_hi = 0.0
            pos_imb_streak = 0
            saw_above_pdh = False
            saw_cvd_pos = False
            taken = set()
            is_h2 = (dates.index(d) >= split_idx)
            is_up = (day_ret[d] > 0)

            for i5, (t, o, h, l, c, v, dlt, m1_end_idx) in enumerate(b5):
                vr5 = (v / (sum(vol5_buf[-20:]) / len(vol5_buf[-20:]))) if len(vol5_buf) >= 20 and sum(vol5_buf[-20:]) > 0 else 0.0
                vol5_buf.append(v)

                # Update VWAP & CVD
                typ = (h + l + c) / 3.0
                cpv += typ * v
                cv += v
                vwap = cpv / cv if cv > 0 else c
                cvd += dlt
                if cvd > 0:
                    saw_cvd_pos = True
                if h > pdh:
                    saw_above_pdh = True
                dpct = (dlt / v * 100.0) if v > 0 else 0.0
                prev_streak = pos_imb_streak
                pos_imb_streak = (pos_imb_streak + 1) if (dpct >= 40.0 and c > o) else 0

                if not ("09:30" <= t <= "11:30") or vr5 > 20.0:
                    if h > sess_hi:
                        sess_hi = h
                        prev_cvd_at_hi = cvd
                    continue

                rng = h - l
                body_ratio = (abs(c - o) / rng) if rng > 0 else 1.0

                # OF1: CVD Bearish Divergence at new high (> PDH or > sess_hi)
                if ("OF1_CVD_Divergence_Short" not in taken and sess_hi > 0 and prev_cvd_at_hi is not None
                        and h > max(sess_hi, pdh) and cvd < prev_cvd_at_hi and c < o):
                    ep = c
                    sl = h + 0.002 * c
                    rp = (sl - ep) / ep if ep > 0 else 0
                    if 0.004 <= rp <= 0.025 and sl > ep:
                        r = sim_m1(m1, m1_end_idx, "SHORT", ep, sl, ep - 1.5 * (sl - ep))
                        if r:
                            res["OF1_CVD_Divergence_Short"].append({"d": d, "t": t, "sym": sym, "out": r[0], "r": r[1], "h2": is_h2, "up": is_up})
                            taken.add("OF1_CVD_Divergence_Short")

                # OF2: Passive Absorption (RVOL>=2.5x, tiny body <=30%, poked above PDH, closed back <= PDH)
                if ("OF2_Absorption_Short" not in taken and vr5 >= 2.5 and body_ratio <= 0.30
                        and h > pdh and c <= pdh and dpct <= 20.0):
                    ep = c
                    sl = h + 0.0025 * c
                    rp = (sl - ep) / ep if ep > 0 else 0
                    if 0.004 <= rp <= 0.025 and sl > ep:
                        r = sim_m1(m1, m1_end_idx, "SHORT", ep, sl, ep - 1.5 * (sl - ep))
                        if r:
                            res["OF2_Absorption_Short"].append({"d": d, "t": t, "sym": sym, "out": r[0], "r": r[1], "h2": is_h2, "up": is_up})
                            taken.add("OF2_Absorption_Short")

                # OF3: Stacked Bullish Imbalance Breakout LONG (3 consecutive 5m bars delta>=+40%, breaking ORB/PDH)
                if ("OF3_Imbalance_Breakout_Long" not in taken and pos_imb_streak >= 3
                        and orb_hi > 0 and c > orb_hi and vr5 >= 1.5):
                    ep = c
                    sl = min(l, b5[i5 - 1][3]) - 0.001 * c
                    rp = (ep - sl) / ep if ep > 0 else 0
                    if 0.004 <= rp <= 0.025 and sl < ep:
                        r = sim_m1(m1, m1_end_idx, "LONG", ep, sl, ep + 1.5 * (ep - sl))
                        if r:
                            res["OF3_Imbalance_Breakout_Long"].append({"d": d, "t": t, "sym": sym, "out": r[0], "r": r[1], "h2": is_h2, "up": is_up})
                            taken.add("OF3_Imbalance_Breakout_Long")

                # OF4: CVD Flip (<0 after >0) + VWAP Reclaim (<VWAP) after sweeping PDH
                if ("OF4_CVD_Flip_VWAP_Short" not in taken and saw_above_pdh and saw_cvd_pos
                        and cvd < 0 and c < vwap and c < pdh and c < o and vr5 >= 1.2):
                    ep = c
                    sl = max(h, pdh) + 0.002 * c
                    rp = (sl - ep) / ep if ep > 0 else 0
                    if 0.004 <= rp <= 0.025 and sl > ep:
                        r = sim_m1(m1, m1_end_idx, "SHORT", ep, sl, ep - 1.5 * (sl - ep))
                        if r:
                            res["OF4_CVD_Flip_VWAP_Short"].append({"d": d, "t": t, "sym": sym, "out": r[0], "r": r[1], "h2": is_h2, "up": is_up})
                            taken.add("OF4_CVD_Flip_VWAP_Short")

                if h > sess_hi:
                    sess_hi = h
                    prev_cvd_at_hi = cvd

    print(f"=== 4 ORDER FLOW STRATEGIES (Fyers 220 F&O x {len(dates)-1} days | MIS_COST=0.06% | 1.5R Target) ===\n")
    report = {}
    for nm in names:
        tr = res[nm]
        sa = stats(tr)
        sh1 = stats([x for x in tr if not x["h2"]])
        sh2 = stats([x for x in tr if x["h2"]])
        sup = stats([x for x in tr if x["up"]])
        sdn = stats([x for x in tr if not x["up"]])
        report[nm] = {"all": sa, "h1": sh1, "h2": sh2, "up": sup, "dn": sdn}
        print(f">>> {nm}")
        print(f"  ALL     : n={sa['n']:3d} | WR={sa['wr']:5.1f}% {sa['ci']} | TP={sa['tp']:2d} SL={sa['sl']:2d} | PF={sa['pf']:4.2f} | TotR={sa['tot_r']:+6.1f} | DD={sa['dd']:4.1f}R | Rs {sa['pnl']:+7.0f}")
        print(f"  H1 / H2 : H1 PF={sh1['pf']:4.2f} ({sh1['tot_r']:+5.1f}R, n={sh1['n']:3d}) | H2(OOS) PF={sh2['pf']:4.2f} ({sh2['tot_r']:+5.1f}R, n={sh2['n']:3d})")
        print(f"  UP / DN : UP PF={sup['pf']:4.2f} ({sup['tot_r']:+5.1f}R, n={sup['n']:3d}) | DN      PF={sdn['pf']:4.2f} ({sdn['tot_r']:+5.1f}R, n={sdn['n']:3d})")
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
