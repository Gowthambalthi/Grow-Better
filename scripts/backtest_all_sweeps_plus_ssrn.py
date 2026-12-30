"""Genuine full-universe backtest:
- ALL 7 existing 15m Liquidity Sweep engines (Pure, EQH10D, DS0930, DS1000, V9 3D, EQH15D, MTF20D)
- 6 NEW SSRN-backed Liquidity Sweep strategies & upgrades (including LONG PDL mirrors!)

Universe: 998 NSE stocks x 138 sessions (data/ohlcv_15m/*.json)
Exact Wilder 14-bar ATR15 + rolling prior-20-bar volume (bars20 <= 20.0x)
Friction: MIS_COST = 0.0006 (0.06% round-trip)
Split: Train (< 2026-07-01) vs OOS (>= 2026-07-01)
R-multiple: R = Net PnL / Initial Cash Risk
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
CAPITAL_RISK = 1000.0
OUT_PATH = "data/all_sweeps_plus_ssrn_report.json"


def wilson_ci(wins, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = wins / n
    d = 1.0 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / d
    return (max(0.0, c - h) * 100.0, min(1.0, c + h) * 100.0)


def find_eqh(prior_highs, lookback, tol=0.003, unbroken=False):
    if len(prior_highs) < lookback:
        return 0.0
    w = prior_highs[-lookback:]
    mx = max(w)
    best = 0.0
    for hi in w:
        if hi <= 0:
            continue
        cl = [x for x in w if abs(x - hi) / hi <= tol]
        if len(cl) >= 2:
            c_hi = max(cl)
            if unbroken and mx > c_hi * (1.0 + tol):
                continue
            if c_hi > best:
                best = c_hi
    return best


def sim_trade(bs, idx, side, ep, sl, tgt):
    risk = abs(ep - sl)
    if risk <= 0 or ep <= 0:
        return None
    exit_p = bs[-1][4]
    out = "EOD"
    for j in range(idx + 1, len(bs)):
        _, _, h2, l2, c2, _ = bs[j]
        if side == "SHORT":
            if h2 >= sl:
                exit_p = sl
                out = "SL"
                break
            if l2 <= tgt:
                exit_p = tgt
                out = "TP"
                break
        else:
            if l2 <= sl:
                exit_p = sl
                out = "SL"
                break
            if h2 >= tgt:
                exit_p = tgt
                out = "TP"
                break
    gross = ((ep - exit_p) / ep) if side == "SHORT" else ((exit_p - ep) / ep)
    net = gross - MIS_COST
    return out, (net * ep) / risk


def calc_stats(trs, sessions):
    n = len(trs)
    if n == 0:
        return {"n": 0, "per_d": 0.0, "wr": 0.0, "ci": [0, 0], "tp": 0, "sl": 0, "pf": 0.0, "er": 0.0, "tot_r": 0.0, "pnl": 0, "dd": 0.0}
    wins = sum(1 for x in trs if x["r"] > 0)
    tps = sum(1 for x in trs if x["out"] == "TP")
    sls = sum(1 for x in trs if x["out"] == "SL")
    wr = wins / n * 100.0
    wl, wh = wilson_ci(wins, n)
    gp = sum(x["r"] for x in trs if x["r"] > 0)
    gl = abs(sum(x["r"] for x in trs if x["r"] <= 0))
    pf = (gp / gl) if gl > 0 else 99.0
    rs = [x["r"] for x in trs]
    tot_r = sum(rs)
    eq = pk = dd = 0.0
    for x in sorted(trs, key=lambda z: (z["date"], z["t"])):
        eq += x["r"]
        if eq > pk:
            pk = eq
        if pk - eq > dd:
            dd = pk - eq
    return {
        "n": n, "per_d": round(n / max(1, sessions), 2),
        "wr": round(wr, 1), "ci": [round(wl, 1), round(wh, 1)],
        "tp": tps, "sl": sls, "pf": round(pf, 2),
        "er": round(tot_r / n, 3), "tot_r": round(tot_r, 2),
        "pnl": round(tot_r * CAPITAL_RISK), "dd": round(dd, 1),
    }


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

    per_sym = {}
    b_up = defaultdict(int)
    b_tot = defaultdict(int)
    all_dates = set()

    for fp in sorted(glob.glob("data/ohlcv_15m/*.json")):
        sym = os.path.splitext(os.path.basename(fp))[0]
        if uni and sym not in uni:
            continue
        raw = json.load(open(fp, encoding="utf-8"))
        bars = (raw.get("candles") or raw.get("bars")) if isinstance(raw, dict) else raw
        if not bars:
            continue
        dmap = defaultdict(list)
        for b in bars:
            dt = str(b[0])
            if len(dt) < 16:
                continue
            d, t = dt[:10], dt[11:16]
            if "09:15" <= t <= "15:15":
                dmap[d].append((t, float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5])))
                all_dates.add(d)
        if not dmap:
            continue
        for d, bs in dmap.items():
            bs.sort(key=lambda x: x[0])
            o0 = bs[0][1] if bs[0][0] == "09:15" else 0.0
            if o0 > 0:
                for t, o, h, l, c, v in bs:
                    if "09:30" <= t <= "11:30":
                        b_tot[(d, t)] += 1
                        if c > o0:
                            b_up[(d, t)] += 1
        per_sym[sym] = dict(dmap)

    dates = sorted(all_dates)
    tr_days = sum(1 for d in dates if d < SPLIT_DATE)
    oo_days = sum(1 for d in dates if d >= SPLIT_DATE)
    breadth = {k: (b_up[k] / b_tot[k] * 100.0) if b_tot[k] >= 100 else 50.0 for k in b_tot}
    print(f"Loaded {len(per_sym)} NSE stocks across {len(dates)} sessions ({dates[0]} -> {dates[-1]}) | Train={tr_days}d | OOS={oo_days}d")

    names = [
        # Existing 7
        "1_pure_sweep_2R",
        "2_eqh_10d_unbroken_15R",
        "3_pdh_orb_ds_0930_175R",
        "4_pdh_orb_ds_1000_10R",
        "5_v9_3d_high_2R",
        "6_eqh_15d_high_2R",
        "7_mtf_20d_high_2R",
        # New SSRN strategies & upgrades
        "S1_ssrn_vwap_stretch_tgtVWAP",
        "S2_ssrn_climax_exhaust_15R",
        "S3_ssrn_pdl_sweep_LONG_15R",
        "S4_ssrn_pdl_orb_ds_LONG_15R",
        "S5_pure_plus_vwap1ATR_2R",
        "S6_pure_plus_gapup_2R",
    ]
    trades = {n: [] for n in names}

    def record(name, d, t, sym, bs, idx, side, ep, sl, tgt):
        risk = abs(ep - sl)
        rp = risk / ep if ep > 0 else 0.0
        if not (0.005 <= rp <= 0.035):
            return False
        res = sim_trade(bs, idx, side, ep, sl, tgt)
        if res is None:
            return False
        out, rm = res
        trades[name].append({"date": d, "t": t, "sym": sym, "oos": d >= SPLIT_DATE, "out": out, "r": rm})
        return True

    for sym, dmap in per_sym.items():
        sd = sorted(dmap.keys())
        d_hi = {d: max(x[2] for x in dmap[d]) for d in sd}
        d_lo = {d: min(x[3] for x in dmap[d]) for d in sd}
        d_cl = {d: dmap[d][-1][4] for d in sd}
        prev_c = None
        atr15 = None
        tr_buf = []
        vol_buf = []

        for di, d in enumerate(sd):
            bs = dmap[d]
            pdh = d_hi[sd[di - 1]] if di >= 1 else 0.0
            pdl = d_lo[sd[di - 1]] if di >= 1 else 0.0
            pdc = d_cl[sd[di - 1]] if di >= 1 else 0.0
            pd_ret = ((pdc - d_cl[sd[di - 2]]) / d_cl[sd[di - 2]] * 100.0) if di >= 2 and d_cl[sd[di - 2]] > 0 else 0.0
            h3 = max(d_hi[sd[k]] for k in range(di - 3, di)) if di >= 3 else 0.0
            h20 = max(d_hi[sd[k]] for k in range(di - 20, di)) if di >= 20 else 0.0
            eqh10 = find_eqh([d_hi[sd[k]] for k in range(di)], 10, unbroken=True) if di >= 10 else 0.0
            eqh15 = find_eqh([d_hi[sd[k]] for k in range(di)], 15, unbroken=False) if di >= 15 else 0.0
            orb_hi = bs[0][2] if bs[0][0] == "09:15" else 0.0
            orb_lo = bs[0][3] if bs[0][0] == "09:15" else 0.0
            day_open = bs[0][1] if bs else 0.0
            gap_up = (pdc > 0 and day_open > pdc)

            cum_pv = cum_v = 0.0
            prior_hi = 0.0
            prior_lo = 1e18
            green_streak = 0
            taken = set()

            for idx, (t, o, h, l, c, v) in enumerate(bs):
                tr = (h - l) if prev_c is None else max(h - l, abs(h - prev_c), abs(l - prev_c))
                if atr15 is None:
                    tr_buf.append(tr)
                    if len(tr_buf) == 14:
                        atr15 = sum(tr_buf) / 14.0
                else:
                    atr15 = (atr15 * 13.0 + tr) / 14.0
                prev_c = c

                vr = (v / (sum(vol_buf[-20:]) / len(vol_buf[-20:]))) if len(vol_buf) >= 20 and sum(vol_buf[-20:]) > 0 else 0.0
                vol_buf.append(v)

                typ = (h + l + c) / 3.0
                cum_pv += typ * v
                cum_v += v
                vwap = (cum_pv / cum_v) if cum_v > 0 else c

                prev_greens = green_streak
                green_streak = (green_streak + 1) if c > o else 0

                if di >= 2 and atr15 and atr15 > 0 and 0 < vr <= 20.0 and "09:30" <= t <= "11:30":
                    rng = h - l
                    hi_w = ((h - max(o, c)) / rng) if rng > 0 else 0.0
                    lo_w = ((min(o, c) - l) / rng) if rng > 0 else 0.0
                    br = breadth.get((d, t), 50.0)
                    short_ok = (br <= 55.0 and pd_ret <= 1.5)
                    long_ok = (br >= 45.0 and pd_ret >= -1.5)

                    # 1. Pure Sweep (2.0R)
                    if short_ok and "1_pure_sweep_2R" not in taken and t <= "11:15" and prior_hi < pdh and vr >= 2.0 and h > pdh and c < pdh and hi_w >= 0.70 and (h - pdh) >= 0.15 * atr15:
                        sl = h + 0.5 * atr15
                        if record("1_pure_sweep_2R", d, t, sym, bs, idx, "SHORT", c, sl, c - max(2.0 * (sl - c), c * 0.008)):
                            taken.add("1_pure_sweep_2R")

                    # 2. EQH 10D Unbroken (1.5R)
                    if short_ok and "2_eqh_10d_unbroken_15R" not in taken and eqh10 > 0 and t <= "11:15" and prior_hi < eqh10 and vr >= 1.5 and h > eqh10 and c < eqh10 and hi_w >= 0.70 and (h - eqh10) >= 0.15 * atr15:
                        sl = h + 0.5 * atr15
                        if record("2_eqh_10d_unbroken_15R", d, t, sym, bs, idx, "SHORT", c, sl, c - max(1.5 * (sl - c), c * 0.008)):
                            taken.add("2_eqh_10d_unbroken_15R")

                    # 3 & 4. PDH+ORB DS
                    if short_ok and orb_hi > 0 and pdh > 0 and abs(pdh - orb_hi) / pdh <= 0.008 and vr >= 1.5 and h > max(pdh, orb_hi) and c < min(pdh, orb_hi):
                        if "3_pdh_orb_ds_0930_175R" not in taken and "09:30" <= t <= "09:59" and hi_w >= 0.60:
                            sl = h + 0.5 * atr15
                            if record("3_pdh_orb_ds_0930_175R", d, t, sym, bs, idx, "SHORT", c, sl, c - max(1.75 * (sl - c), c * 0.008)):
                                taken.add("3_pdh_orb_ds_0930_175R")
                        if "4_pdh_orb_ds_1000_10R" not in taken and "10:00" <= t <= "11:30" and hi_w >= 0.70:
                            sl = h + 0.5 * atr15
                            if record("4_pdh_orb_ds_1000_10R", d, t, sym, bs, idx, "SHORT", c, sl, c - max(1.0 * (sl - c), c * 0.008)):
                                taken.add("4_pdh_orb_ds_1000_10R")

                    # 5. V9 (3D High, 2.0R)
                    if short_ok and "5_v9_3d_high_2R" not in taken and h3 > 0 and t <= "11:15" and prior_hi < h3 and vr >= 2.0 and h > h3 and c < h3 and hi_w >= 0.70 and (h - h3) >= 0.25 * atr15:
                        sl = h + 0.5 * atr15
                        if record("5_v9_3d_high_2R", d, t, sym, bs, idx, "SHORT", c, sl, c - max(2.0 * (sl - c), c * 0.008)):
                            taken.add("5_v9_3d_high_2R")

                    # 6. EQH 15D High (0.75 ATR SL, 2.0R)
                    if short_ok and "6_eqh_15d_high_2R" not in taken and eqh15 > 0 and t <= "11:15" and prior_hi < eqh15 and vr >= 2.0 and h > eqh15 and c < eqh15 and hi_w >= 0.70 and (h - eqh15) >= 0.25 * atr15:
                        sl = h + 0.75 * atr15
                        if record("6_eqh_15d_high_2R", d, t, sym, bs, idx, "SHORT", c, sl, c - max(2.0 * (sl - c), c * 0.010)):
                            taken.add("6_eqh_15d_high_2R")

                    # 7. MTF 20D High (w>=65%, 2.0R)
                    if short_ok and "7_mtf_20d_high_2R" not in taken and h20 > 0 and t <= "11:15" and prior_hi < h20 and vr >= 2.0 and h > h20 and c < h20 and hi_w >= 0.65:
                        sl = h + 0.5 * atr15
                        if record("7_mtf_20d_high_2R", d, t, sym, bs, idx, "SHORT", c, sl, c - max(2.0 * (sl - c), c * 0.008)):
                            taken.add("7_mtf_20d_high_2R")

                    # S1. SSRN VWAP Stretch Snapback (target = VWAP!)
                    if short_ok and "S1_ssrn_vwap_stretch_tgtVWAP" not in taken and t <= "11:15" and prior_hi < pdh and vr >= 1.5 and h > pdh and c < pdh and hi_w >= 0.60 and (h - vwap) >= 1.5 * atr15 and vwap < c:
                        sl = h + 0.5 * atr15
                        if record("S1_ssrn_vwap_stretch_tgtVWAP", d, t, sym, bs, idx, "SHORT", c, sl, vwap):
                            taken.add("S1_ssrn_vwap_stretch_tgtVWAP")

                    # S2. SSRN Volume Climax + Rally Exhaustion (RVOL>=3x, >=2 prior green bars, pierce>=0.25 ATR)
                    if short_ok and "S2_ssrn_climax_exhaust_15R" not in taken and t <= "11:15" and prior_hi < pdh and vr >= 3.0 and prev_greens >= 2 and h > pdh and c < pdh and hi_w >= 0.65 and (h - pdh) >= 0.25 * atr15:
                        sl = h + 0.5 * atr15
                        if record("S2_ssrn_climax_exhaust_15R", d, t, sym, bs, idx, "SHORT", c, sl, c - max(1.5 * (sl - c), c * 0.008)):
                            taken.add("S2_ssrn_climax_exhaust_15R")

                    # S3. SSRN PDL Sweep LONG (Mirror on neutral/bull days!)
                    if long_ok and "S3_ssrn_pdl_sweep_LONG_15R" not in taken and pdl > 0 and t <= "11:15" and prior_lo > pdl and vr >= 2.0 and l < pdl and c > pdl and lo_w >= 0.70 and (pdl - l) >= 0.15 * atr15:
                        sl = l - 0.5 * atr15
                        if record("S3_ssrn_pdl_sweep_LONG_15R", d, t, sym, bs, idx, "LONG", c, sl, c + max(1.5 * (c - sl), c * 0.008)):
                            taken.add("S3_ssrn_pdl_sweep_LONG_15R")

                    # S4. SSRN PDL+ORB Double-Sweep LONG
                    if long_ok and "S4_ssrn_pdl_orb_ds_LONG_15R" not in taken and orb_lo > 0 and pdl > 0 and abs(pdl - orb_lo) / pdl <= 0.008 and vr >= 1.5 and l < min(pdl, orb_lo) and c > max(pdl, orb_lo) and lo_w >= 0.65:
                        sl = l - 0.5 * atr15
                        if record("S4_ssrn_pdl_orb_ds_LONG_15R", d, t, sym, bs, idx, "LONG", c, sl, c + max(1.5 * (c - sl), c * 0.008)):
                            taken.add("S4_ssrn_pdl_orb_ds_LONG_15R")

                    # S5. Pure + VWAP stretch >= 1.0 ATR15
                    if short_ok and "S5_pure_plus_vwap1ATR_2R" not in taken and t <= "11:15" and prior_hi < pdh and vr >= 2.0 and h > pdh and c < pdh and hi_w >= 0.70 and (h - pdh) >= 0.15 * atr15 and (h - vwap) >= 1.0 * atr15:
                        sl = h + 0.5 * atr15
                        if record("S5_pure_plus_vwap1ATR_2R", d, t, sym, bs, idx, "SHORT", c, sl, c - max(2.0 * (sl - c), c * 0.008)):
                            taken.add("S5_pure_plus_vwap1ATR_2R")

                    # S6. Pure + Gap-Up Fade (open > prior close)
                    if short_ok and gap_up and "S6_pure_plus_gapup_2R" not in taken and t <= "11:15" and prior_hi < pdh and vr >= 2.0 and h > pdh and c < pdh and hi_w >= 0.70 and (h - pdh) >= 0.15 * atr15:
                        sl = h + 0.5 * atr15
                        if record("S6_pure_plus_gapup_2R", d, t, sym, bs, idx, "SHORT", c, sl, c - max(2.0 * (sl - c), c * 0.008)):
                            taken.add("S6_pure_plus_gapup_2R")

                if h > prior_hi:
                    prior_hi = h
                if l < prior_lo:
                    prior_lo = l

    report = {"symbols": len(per_sym), "sessions": len(dates), "from": dates[0], "to": dates[-1], "strategies": {}}
    print("\n" + "=" * 122)
    print(f"{'STRATEGY':30s} | {'n (/d)':9s} | {'WR% [CI]':17s} | {'TP/SL':7s} | {'PF':4s} | {'TR':4s} | {'OOS':4s} | {'TotR':6s} | {'DD':5s} | {'PnL(1k)'}")
    print("-" * 122)
    for nm in names:
        trs = trades[nm]
        sa = calc_stats(trs, len(dates))
        st = calc_stats([x for x in trs if not x["oos"]], tr_days)
        so = calc_stats([x for x in trs if x["oos"]], oo_days)
        report["strategies"][nm] = {"all": sa, "train": st, "oos": so}
        print(
            f"{nm:30s} | {sa['n']:3d}({sa['per_d']:.2f}) | {sa['wr']:4.1f}% [{sa['ci'][0]:4.1f},{sa['ci'][1]:4.1f}] | "
            f"{sa['tp']:2d}/{sa['sl']:3d}  | {sa['pf']:4.2f} | {st['pf']:4.2f} | {so['pf']:4.2f} | "
            f"{sa['tot_r']:+6.1f} | {sa['dd']:4.1f}R | Rs {sa['pnl']:+7.0f}"
        )
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
