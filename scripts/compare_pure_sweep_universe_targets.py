"""Compare Pure 15m Liquidity Sweep across:
1. Full 1,006 NSE universe vs F&O 220 only vs Non-F&O (Mid/Small)
2. Train (< 2026-07-01) vs OOS (>= 2026-07-01)
3. Target multiples: 1.25R vs 1.50R vs 2.00R

Realistic MIS friction: 0.06% round-trip (MIS_COST = 0.0006).
R = Net PnL / Initial Cash Risk.
"""

import glob
import json
import math
import os
import pickle
import warnings
from collections import defaultdict

warnings.filterwarnings("ignore")

MIS_COST = 0.0006
SPLIT_DATE = "2026-07-01"
CAPITAL_RISK = 1000.0


def wilson_ci(wins, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = wins / n
    d = 1.0 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / d
    return (max(0.0, c - h) * 100.0, min(1.0, c + h) * 100.0)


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
    with open("data/fyers_30d_1m_cache.pkl", "rb") as f:
        fno_syms = set(pickle.load(f).keys())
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

    files = sorted(glob.glob("data/ohlcv_15m/*.json"))
    data = {}
    all_dates = set()
    for fp in files:
        sym = os.path.splitext(os.path.basename(fp))[0]
        if uni and sym not in uni:
            continue
        raw = json.load(open(fp, encoding="utf-8"))
        bars = (raw.get("candles") or raw.get("bars")) if isinstance(raw, dict) else raw
        if not bars:
            continue
        dmap = defaultdict(dict)
        for b in bars:
            if isinstance(b, dict):
                dt = str(b.get("t") or b.get("dt") or b.get("time") or "")
                o, h, l, c, v = float(b["o"]), float(b["h"]), float(b["l"]), float(b["c"]), float(b.get("v", 0))
            else:
                dt = str(b[0])
                o, h, l, c, v = float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5])
            if len(dt) < 16:
                continue
            d = dt[:10]
            t = dt[11:16]
            if "09:15" <= t <= "15:15":
                dmap[d][t] = (o, h, l, c, v)
                all_dates.add(d)
        if dmap:
            data[sym] = dict(dmap)

    dates = sorted(all_dates)
    print(f"Loaded {len(data)} symbols (F&O overlap={len(set(data) & fno_syms)}) across {len(dates)} sessions: {dates[0]} -> {dates[-1]}")

    # Precompute daily OHLC and breadth per (date, bar)
    daily = defaultdict(dict)
    breadth = {}  # (d, t) -> pct_up
    for sym, dmap in data.items():
        for d, bm in dmap.items():
            ks = sorted(bm.keys())
            if not ks:
                continue
            daily[sym][d] = (bm[ks[0]][0], max(bm[k][1] for k in ks), min(bm[k][2] for k in ks), bm[ks[-1]][3])

    for d in dates:
        for t in ("09:30", "09:45", "10:00", "10:15", "10:30", "10:45", "11:00", "11:15"):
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

    vol_hist = defaultdict(lambda: defaultdict(list))
    results = {r: [] for r in (1.25, 1.50, 2.00)}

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
                ks = sorted(bm.keys())
                prior_hi = 0.0
                taken = False
                for idx, t in enumerate(ks):
                    o, h, l, c, v = bm[t]
                    if not taken and "09:30" <= t <= "11:15" and prior_hi < pdh:
                        if breadth.get((d, t), 50.0) <= 55.0:
                            vh = vol_hist[sym][t]
                            vb = (sum(vh[-20:]) / len(vh[-20:])) if vh else 0.0
                            vr = (v / vb) if vb > 0 else 0.0
                            rng = h - l
                            hi_w = ((h - max(o, c)) / rng) if rng > 0 else 0.0
                            if 2.0 <= vr <= 20.0 and h > pdh and c < pdh and hi_w >= 0.70 and (h - pdh) >= 0.15 * atr15:
                                ep = c
                                sl = h + 0.5 * atr15
                                rp = (sl - ep) / ep if ep > 0 else 0.0
                                if 0.005 <= rp <= 0.035:
                                    risk = sl - ep
                                    for r_tgt in (1.25, 1.50, 2.00):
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
                                        results[r_tgt].append({
                                            "date": d, "sym": sym, "is_fno": sym in fno_syms,
                                            "is_oos": d >= SPLIT_DATE, "out": out, "r": r_mult,
                                        })
                                    taken = True
                    if h > prior_hi:
                        prior_hi = h
        for sym, dmap in data.items():
            bm = dmap.get(d)
            if not bm:
                continue
            for t, vals in bm.items():
                vol_hist[sym][t].append(vals[4])

    for r_tgt in (1.25, 1.50, 2.00):
        trs = results[r_tgt]
        print(f"\n=== PURE 15m SWEEP | Target = {r_tgt:.2f}R ===")
        print("  ALL 1006  :", summarize(trs))
        print("    TRAIN   :", summarize([x for x in trs if not x["is_oos"]]))
        print("    OOS     :", summarize([x for x in trs if x["is_oos"]]))
        fno_t = [x for x in trs if x["is_fno"]]
        non_t = [x for x in trs if not x["is_fno"]]
        print("  F&O 220   :", summarize(fno_t))
        print("    F&O OOS :", summarize([x for x in fno_t if x["is_oos"]]))
        print("  NON-F&O   :", summarize(non_t))
        print("    NON OOS :", summarize([x for x in non_t if x["is_oos"]]))


if __name__ == "__main__":
    main()
