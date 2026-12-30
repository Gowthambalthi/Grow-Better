"""Compare 1.25R / 1.50R / 2.00R targets across ALL 4 live 15m Liquidity Sweep engines
on the full 1,006-stock x 138-session NSE dataset (data/ohlcv_15m/).

Train < 2026-07-01 | OOS >= 2026-07-01
Realistic MIS friction: 0.06% round-trip (MIS_COST = 0.0006).
R = Net PnL / Initial Cash Risk.
"""

import glob
import json
import math
import os
import warnings
from collections import defaultdict

warnings.filterwarnings("ignore")

MIS_COST = 0.0006
SPLIT_DATE = "2026-07-01"


def wilson_ci(wins, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = wins / n
    d = 1.0 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / d
    return (max(0.0, c - h) * 100.0, min(1.0, c + h) * 100.0)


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


def sim_15m(bm, ks, idx, ep, sl, r_tgt):
    risk = sl - ep
    if risk <= 0 or ep <= 0:
        return None
    tgt = ep - max(r_tgt * risk, ep * 0.010)
    exit_p = bm[ks[-1]][3]
    out = "EOD"
    for k2 in ks[idx + 1:]:
        _, h2, l2, c2, _ = bm[k2]
        if h2 >= sl:
            exit_p = sl
            out = "SL"
            break
        if l2 <= tgt:
            exit_p = tgt
            out = "TP"
            break
    net_ret = (ep - exit_p) / ep - MIS_COST
    r_mult = (net_ret * ep) / risk
    return out, r_mult


def summarize(trs):
    n = len(trs)
    if n == 0:
        return "n=  0"
    wins = sum(1 for x in trs if x["r"] > 0)
    tps = sum(1 for x in trs if x["out"] == "TP")
    sls = sum(1 for x in trs if x["out"] == "SL")
    wr = wins / n * 100.0
    wl, wh = wilson_ci(wins, n)
    gp = sum(x["r"] for x in trs if x["r"] > 0)
    gl = abs(sum(x["r"] for x in trs if x["r"] <= 0))
    pf = (gp / gl) if gl > 0 else 99.0
    er = sum(x["r"] for x in trs) / n
    return f"n={n:3d} | WR={wr:5.1f}% [{wl:4.1f}-{wh:4.1f}] | TP={tps:3d} SL={sls:3d} | PF={pf:4.2f} | E(R)={er:+.3f}"


def main():
    with open("data/universe_filtered.json", encoding="utf-8") as f:
        uni_raw = json.load(f)
    uni = set()
    if isinstance(uni_raw, list):
        uni = {x["symbol"] if isinstance(x, dict) else str(x) for x in uni_raw}
    elif isinstance(uni_raw, dict):
        for k in ("stocks", "symbols", "universe"):
            if isinstance(uni_raw.get(k), list):
                uni = {x["symbol"] if isinstance(x, dict) else str(x) for x in uni_raw[k]}
                break

    data = {}
    all_dates = set()
    for fp in sorted(glob.glob("data/ohlcv_15m/*.json")):
        sym = os.path.splitext(os.path.basename(fp))[0]
        if uni and sym not in uni:
            continue
        raw = json.load(open(fp, encoding="utf-8"))
        bars = (raw.get("candles") or raw.get("bars")) if isinstance(raw, dict) else raw
        if not bars:
            continue
        dmap = defaultdict(dict)
        for b in bars:
            dt = str(b[0])
            if len(dt) < 16:
                continue
            d, t = dt[:10], dt[11:16]
            if "09:15" <= t <= "15:15":
                dmap[d][t] = (float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5]))
                all_dates.add(d)
        if dmap:
            data[sym] = dict(dmap)

    dates = sorted(all_dates)
    print(f"Loaded {len(data)} symbols across {len(dates)} sessions: {dates[0]} -> {dates[-1]}")

    daily = defaultdict(dict)
    for sym, dmap in data.items():
        for d, bm in dmap.items():
            ks = sorted(bm.keys())
            if ks:
                daily[sym][d] = (bm[ks[0]][0], max(bm[k][1] for k in ks), min(bm[k][2] for k in ks), bm[ks[-1]][3])

    breadth = {}
    for d in dates:
        for t in ("09:30", "09:45", "10:00", "10:15", "10:30", "10:45", "11:00", "11:15", "11:30"):
            up = tot = 0
            for sym, dmap in data.items():
                bm = dmap.get(d)
                if not bm or "09:15" not in bm or t not in bm:
                    continue
                o0 = bm["09:15"][0]
                ct = bm[t][3]
                if o0 > 0 and ct > 0:
                    tot += 1
                    if ct > o0:
                        up += 1
            breadth[(d, t)] = (up / tot * 100.0) if tot >= 100 else 50.0

    sids = [
        "intraday_15m_pure_liq_sweep",
        "intraday_eqh_10d_unbroken_sweep",
        "intraday_pdh_orb_ds_0930",
        "intraday_pdh_orb_ds_1000",
    ]
    res = {s: {r: [] for r in (1.25, 1.50, 2.00)} for s in sids}
    vol_hist = defaultdict(lambda: defaultdict(list))

    for di, d in enumerate(dates):
        if di >= 2:
            for sym, dmap in data.items():
                bm = dmap.get(d)
                if not bm:
                    continue
                pds = [pd for pd in dates[:di] if pd in daily[sym]]
                if len(pds) < 2:
                    continue
                pdh = daily[sym][pds[-1]][1]
                pc = daily[sym][pds[-1]][3]
                ppc = daily[sym][pds[-2]][3]
                pd_ret = ((pc - ppc) / ppc * 100.0) if ppc > 0 else 0.0
                if pd_ret > 1.5:
                    continue
                trs = [daily[sym][x][1] - daily[sym][x][2] for x in pds[-10:]]
                atr15 = (sum(trs) / len(trs)) / 5.0 if trs else 0.0
                if atr15 <= 0:
                    continue
                eqh_10d = find_eqh_10d([daily[sym][x][1] for x in pds])
                orb = bm.get("09:15")
                orb_hi = orb[1] if orb else 0.0
                ks = sorted(bm.keys())
                prior_hi = 0.0
                taken = set()

                for idx, t in enumerate(ks):
                    o, h, l, c, v = bm[t]
                    if "09:30" <= t <= "11:30" and breadth.get((d, t), 50.0) <= 55.0:
                        vh = vol_hist[sym][t]
                        vb = (sum(vh[-20:]) / len(vh[-20:])) if vh else 0.0
                        vr = (v / vb) if vb > 0 else 0.0
                        rng = h - l
                        hi_w = ((h - max(o, c)) / rng) if rng > 0 else 0.0

                        if 0 < vr <= 20.0:
                            # 1. Pure Liquidity Sweep
                            sid = "intraday_15m_pure_liq_sweep"
                            if (sid not in taken and t <= "11:15" and prior_hi < pdh and vr >= 2.0
                                    and h > pdh and c < pdh and hi_w >= 0.70 and (h - pdh) >= 0.15 * atr15):
                                sl = h + 0.5 * atr15
                                if 0.005 <= (sl - c) / c <= 0.035:
                                    for rt in (1.25, 1.50, 2.00):
                                        out, rm = sim_15m(bm, ks, idx, c, sl, rt)
                                        res[sid][rt].append({"is_oos": d >= SPLIT_DATE, "out": out, "r": rm})
                                    taken.add(sid)

                            # 2. EQH 10D Unbroken
                            sid = "intraday_eqh_10d_unbroken_sweep"
                            if (sid not in taken and eqh_10d > 0 and t <= "11:15" and prior_hi < eqh_10d
                                    and vr >= 1.5 and h > eqh_10d and c < eqh_10d
                                    and hi_w >= 0.70 and (h - eqh_10d) >= 0.15 * atr15):
                                sl = h + 0.5 * atr15
                                if 0.005 <= (sl - c) / c <= 0.035:
                                    for rt in (1.25, 1.50, 2.00):
                                        out, rm = sim_15m(bm, ks, idx, c, sl, rt)
                                        res[sid][rt].append({"is_oos": d >= SPLIT_DATE, "out": out, "r": rm})
                                    taken.add(sid)

                            # 3 & 4. PDH+ORB DS
                            if orb_hi > 0 and pdh > 0 and abs(pdh - orb_hi) / pdh <= 0.008 and vr >= 1.5:
                                ds_hi, ds_lo = max(pdh, orb_hi), min(pdh, orb_hi)
                                if h > ds_hi and c < ds_lo:
                                    for sid, t_lo, t_hi, mw in (
                                        ("intraday_pdh_orb_ds_0930", "09:30", "09:59", 0.60),
                                        ("intraday_pdh_orb_ds_1000", "10:00", "11:30", 0.70),
                                    ):
                                        if sid in taken or not (t_lo <= t <= t_hi) or hi_w < mw:
                                            continue
                                        sl = h + 0.5 * atr15
                                        if 0.005 <= (sl - c) / c <= 0.035:
                                            for rt in (1.25, 1.50, 2.00):
                                                out, rm = sim_15m(bm, ks, idx, c, sl, rt)
                                                res[sid][rt].append({"is_oos": d >= SPLIT_DATE, "out": out, "r": rm})
                                            taken.add(sid)
                    if h > prior_hi:
                        prior_hi = h

        for sym, dmap in data.items():
            bm = dmap.get(d)
            if not bm:
                continue
            for t, vals in bm.items():
                vol_hist[sym][t].append(vals[4])

    for sid in sids:
        print(f"\n=== {sid} ===")
        for rt in (1.25, 1.50, 2.00):
            trs = res[sid][rt]
            print(f"  {rt:.2f}R ALL   : {summarize(trs)}")
            print(f"  {rt:.2f}R TRAIN : {summarize([x for x in trs if not x['is_oos']])}")
            print(f"  {rt:.2f}R OOS   : {summarize([x for x in trs if x['is_oos']])}")


if __name__ == "__main__":
    main()
