"""Empirical NSE backtest of the 3 untested 'Top 5 Draws on Liquidity' concepts:
- #3 Data/News-Wick High Revisit (SHORT rejection after abnormal high-volume wick day)
- #4 HTF Daily Structure Filter (Daily Downtrend Close < EMA20 vs Uptrend Close > EMA20)
     applied to S2 Climax Exhaustion, Pure Sweep, and V9 (3D High)
- #5 Trendline / Low-Resistance Liquidity (descending lower-highs channel):
     TLQ Sweep+Reversal SHORT vs TLQ Breakout LONG

Universe: 998 NSE stocks x 138 sessions (data/ohlcv_15m/*.json)
Train (< 2026-07-01) vs OOS (>= 2026-07-01)
Exact Wilder 14-bar ATR15 + rolling bars20 RVOL (<= 20.0x)
Friction: MIS_COST = 0.0006 (0.06% round-trip)
R = Net PnL / Initial Cash Risk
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
OUT_PATH = "data/five_draws_ssrn_report.json"


def wilson_ci(wins, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = wins / n
    d = 1.0 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / d
    return (max(0.0, c - h) * 100.0, min(1.0, c + h) * 100.0)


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
    return out, ((gross - MIS_COST) * ep) / risk


def calc_stats(trs, days):
    n = len(trs)
    if n == 0:
        return {"n": 0, "per_d": 0.0, "wr": 0.0, "ci": [0, 0], "tp": 0, "sl": 0, "pf": 0.0, "tot_r": 0.0, "pnl": 0, "dd": 0.0}
    w = sum(1 for x in trs if x["r"] > 0)
    tp = sum(1 for x in trs if x["out"] == "TP")
    sl = sum(1 for x in trs if x["out"] == "SL")
    wl, wh = wilson_ci(w, n)
    gp = sum(x["r"] for x in trs if x["r"] > 0)
    gl = abs(sum(x["r"] for x in trs if x["r"] <= 0))
    pf = gp / gl if gl > 0 else 99.0
    tot = sum(x["r"] for x in trs)
    eq = pk = dd = 0.0
    for x in sorted(trs, key=lambda z: (z["d"], z["t"])):
        eq += x["r"]
        pk = max(pk, eq)
        dd = max(dd, pk - eq)
    return {
        "n": n, "per_d": round(n / max(1, days), 2),
        "wr": round(w / n * 100.0, 1), "ci": [round(wl, 1), round(wh, 1)],
        "tp": tp, "sl": sl, "pf": round(pf, 2),
        "tot_r": round(tot, 2), "pnl": round(tot * CAPITAL_RISK), "dd": round(dd, 1),
    }


def main():
    with open("data/universe_filtered.json", encoding="utf-8") as f:
        uni_raw = json.load(f)
    uni = {x["symbol"] if isinstance(x, dict) else str(x) for x in (uni_raw.get("stocks", uni_raw) if isinstance(uni_raw, dict) else uni_raw)}

    per_sym = {}
    b_up = defaultdict(int)
    b_tot = defaultdict(int)
    all_dates = set()

    for fp in sorted(glob.glob("data/ohlcv_15m/*.json")):
        sym = os.path.splitext(os.path.basename(fp))[0]
        if uni and sym not in uni:
            continue
        raw = json.load(open(fp, encoding="utf-8"))
        bars = raw.get("candles") if isinstance(raw, dict) else raw
        if not bars:
            continue
        dm = defaultdict(list)
        for b in bars:
            dt = str(b[0])
            if len(dt) >= 16 and "09:15" <= dt[11:16] <= "15:15":
                dm[dt[:10]].append((dt[11:16], float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5])))
                all_dates.add(dt[:10])
        if not dm:
            continue
        for d, bs in dm.items():
            bs.sort(key=lambda x: x[0])
            o0 = bs[0][1] if bs[0][0] == "09:15" else 0.0
            if o0 > 0:
                for t, o, h, l, c, v in bs:
                    if "09:30" <= t <= "11:30":
                        b_tot[(d, t)] += 1
                        if c > o0:
                            b_up[(d, t)] += 1
        per_sym[sym] = dict(dm)

    dates = sorted(all_dates)
    tr_d = sum(1 for d in dates if d < SPLIT_DATE)
    oo_d = sum(1 for d in dates if d >= SPLIT_DATE)
    breadth = {k: (b_up[k] / b_tot[k] * 100.0) if b_tot[k] >= 100 else 50.0 for k in b_tot}
    print(f"Loaded {len(per_sym)} NSE stocks x {len(dates)} sessions ({dates[0]} -> {dates[-1]}) | Train={tr_d}d | OOS={oo_d}d")

    names = [
        # #3 News / Data Wick
        "D3_NewsWick_Sweep_SHORT_15R",
        # #4 HTF Daily Structure Filter (Downtrend vs Uptrend)
        "D4_S2_Climax_ALL",
        "D4_S2_Climax_DailyDN_LH",
        "D4_S2_Climax_DailyUP_HH",
        "D4_Pure_ALL",
        "D4_Pure_DailyDN_LH",
        "D4_Pure_DailyUP_HH",
        "D4_V9_ALL",
        "D4_V9_DailyDN_LH",
        "D4_V9_DailyUP_HH",
        # #5 Trendline / Low-Resistance Liquidity
        "D5_TLQ_Sweep_SHORT_15R",
        "D5_TLQ_Break_LONG_15R",
    ]
    res = {k: [] for k in names}

    def rec(nm, d, t, sym, bs, idx, side, ep, sl, tgt):
        risk = abs(ep - sl)
        rp = risk / ep if ep > 0 else 0
        if not (0.005 <= rp <= 0.035):
            return False
        out = sim_trade(bs, idx, side, ep, sl, tgt)
        if not out:
            return False
        res[nm].append({"d": d, "t": t, "sym": sym, "oos": d >= SPLIT_DATE, "out": out[0], "r": out[1]})
        return True

    for sym, dm in per_sym.items():
        sd = sorted(dm.keys())
        if len(sd) < 12:
            continue
        d_op = {d: dm[d][0][1] for d in sd}
        d_hi = {d: max(x[2] for x in dm[d]) for d in sd}
        d_lo = {d: min(x[3] for x in dm[d]) for d in sd}
        d_cl = {d: dm[d][-1][4] for d in sd}
        d_vol = {d: sum(x[5] for x in dm[d]) for d in sd}
        d_rng = {d: d_hi[d] - d_lo[d] for d in sd}

        # Precompute Daily EMA20
        d_ema20 = {}
        k_e = 2.0 / 21.0
        ema_v = None
        for d in sd:
            ema_v = d_cl[d] if ema_v is None else (d_cl[d] * k_e + ema_v * (1.0 - k_e))
            d_ema20[d] = ema_v

        prev_c = None
        atr = None
        trb = []
        vb = []

        for di, d in enumerate(sd):
            bs = dm[d]
            pdh = d_hi[sd[di - 1]] if di >= 1 else 0.0
            pdc = d_cl[sd[di - 1]] if di >= 1 else 0.0
            pd_ret = ((pdc - d_cl[sd[di - 2]]) / d_cl[sd[di - 2]] * 100.0) if di >= 2 and d_cl[sd[di - 2]] > 0 else 0.0
            h3 = max(d_hi[sd[k]] for k in range(di - 3, di)) if di >= 3 else 0.0

            # #4 Daily structure: LH/LL downtrend vs HH/HL uptrend
            is_daily_dn = False
            is_daily_up = False
            if di >= 10:
                p_d = sd[di - 1]
                is_daily_dn = (d_cl[p_d] < d_ema20[p_d] and d_hi[sd[di - 1]] < d_hi[sd[di - 2]])
                is_daily_up = (d_cl[p_d] > d_ema20[p_d] and d_hi[sd[di - 1]] > d_hi[sd[di - 2]])

            # #3 Data/News Wick high within prior 5 days
            news_wick_hi = 0.0
            if di >= 11:
                for back in range(1, 6):
                    pd_k = sd[di - back]
                    rng_k = d_rng[pd_k]
                    if rng_k <= 0:
                        continue
                    up_wk = d_hi[pd_k] - max(d_op[pd_k], d_cl[pd_k])
                    avg_v10 = sum(d_vol[sd[j]] for j in range(di - back - 10, di - back)) / 10.0
                    avg_r10 = sum(d_rng[sd[j]] for j in range(di - back - 10, di - back)) / 10.0
                    if avg_v10 > 0 and avg_r10 > 0 and up_wk / rng_k >= 0.50 and d_vol[pd_k] >= 1.5 * avg_v10 and rng_k >= 1.5 * avg_r10:
                        news_wick_hi = max(news_wick_hi, d_hi[pd_k])

            # #5 Descending Trendline Liquidity (prior 3-4 daily highs stepping down smoothly: H[di-3] > H[di-2] > H[di-1])
            tlq_hi = 0.0
            if di >= 4:
                dh1, dh2, dh3 = d_hi[sd[di - 1]], d_hi[sd[di - 2]], d_hi[sd[di - 3]]
                # Smooth descending lower highs (each step <= 2.5% drop, no crash)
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
                    br = breadth.get((d, t), 50.0)
                    short_ok = (br <= 55.0 and pd_ret <= 1.5)

                    # #3 News Wick Revisit SHORT
                    if short_ok and news_wick_hi > 0 and "D3_NewsWick_Sweep_SHORT_15R" not in taken:
                        if prior_hi < news_wick_hi and h > news_wick_hi and c < news_wick_hi and hi_w >= 0.65 and vr >= 1.5:
                            sl = h + 0.5 * atr
                            if rec("D3_NewsWick_Sweep_SHORT_15R", d, t, sym, bs, idx, "SHORT", c, sl, c - max(1.5 * (sl - c), c * 0.008)):
                                taken.add("D3_NewsWick_Sweep_SHORT_15R")

                    # #4 S2 Climax Exhaustion split by Daily Structure
                    if short_ok and prior_hi < pdh and 3.0 <= vr <= 20.0 and prev_g >= 2 and h > pdh and c < pdh and hi_w >= 0.65 and (h - pdh) >= 0.25 * atr:
                        sl = h + 0.5 * atr
                        tgt = c - max(1.5 * (sl - c), c * 0.008)
                        if "D4_S2_Climax_ALL" not in taken and rec("D4_S2_Climax_ALL", d, t, sym, bs, idx, "SHORT", c, sl, tgt):
                            taken.add("D4_S2_Climax_ALL")
                        if is_daily_dn and "D4_S2_Climax_DailyDN_LH" not in taken and rec("D4_S2_Climax_DailyDN_LH", d, t, sym, bs, idx, "SHORT", c, sl, tgt):
                            taken.add("D4_S2_Climax_DailyDN_LH")
                        if is_daily_up and "D4_S2_Climax_DailyUP_HH" not in taken and rec("D4_S2_Climax_DailyUP_HH", d, t, sym, bs, idx, "SHORT", c, sl, tgt):
                            taken.add("D4_S2_Climax_DailyUP_HH")

                    # #4 Pure Sweep split by Daily Structure
                    if short_ok and prior_hi < pdh and vr >= 2.0 and h > pdh and c < pdh and hi_w >= 0.70 and (h - pdh) >= 0.15 * atr:
                        sl = h + 0.5 * atr
                        tgt = c - max(2.0 * (sl - c), c * 0.008)
                        if "D4_Pure_ALL" not in taken and rec("D4_Pure_ALL", d, t, sym, bs, idx, "SHORT", c, sl, tgt):
                            taken.add("D4_Pure_ALL")
                        if is_daily_dn and "D4_Pure_DailyDN_LH" not in taken and rec("D4_Pure_DailyDN_LH", d, t, sym, bs, idx, "SHORT", c, sl, tgt):
                            taken.add("D4_Pure_DailyDN_LH")
                        if is_daily_up and "D4_Pure_DailyUP_HH" not in taken and rec("D4_Pure_DailyUP_HH", d, t, sym, bs, idx, "SHORT", c, sl, tgt):
                            taken.add("D4_Pure_DailyUP_HH")

                    # #4 V9 (3D High) split by Daily Structure
                    if short_ok and h3 > 0 and prior_hi < h3 and vr >= 2.0 and h > h3 and c < h3 and hi_w >= 0.70 and (h - h3) >= 0.25 * atr:
                        sl = h + 0.5 * atr
                        tgt = c - max(2.0 * (sl - c), c * 0.008)
                        if "D4_V9_ALL" not in taken and rec("D4_V9_ALL", d, t, sym, bs, idx, "SHORT", c, sl, tgt):
                            taken.add("D4_V9_ALL")
                        if is_daily_dn and "D4_V9_DailyDN_LH" not in taken and rec("D4_V9_DailyDN_LH", d, t, sym, bs, idx, "SHORT", c, sl, tgt):
                            taken.add("D4_V9_DailyDN_LH")
                        if is_daily_up and "D4_V9_DailyUP_HH" not in taken and rec("D4_V9_DailyUP_HH", d, t, sym, bs, idx, "SHORT", c, sl, tgt):
                            taken.add("D4_V9_DailyUP_HH")

                    # #5 Trendline / Low-Resistance Liquidity
                    if tlq_hi > 0 and prior_hi < tlq_hi and vr >= 2.0:
                        if short_ok and "D5_TLQ_Sweep_SHORT_15R" not in taken and h > tlq_hi and c < tlq_hi and hi_w >= 0.65:
                            sl = h + 0.5 * atr
                            if rec("D5_TLQ_Sweep_SHORT_15R", d, t, sym, bs, idx, "SHORT", c, sl, c - max(1.5 * (sl - c), c * 0.008)):
                                taken.add("D5_TLQ_Sweep_SHORT_15R")
                        if br >= 50.0 and "D5_TLQ_Break_LONG_15R" not in taken and c > tlq_hi and c > o and body_r >= 0.60:
                            sl = l - 0.5 * atr
                            if rec("D5_TLQ_Break_LONG_15R", d, t, sym, bs, idx, "LONG", c, sl, c + max(1.5 * (c - sl), c * 0.008)):
                                taken.add("D5_TLQ_Break_LONG_15R")

                if h > prior_hi:
                    prior_hi = h

    report = {}
    print("\n" + "=" * 116)
    print(f"{'TEST':30s} | {'n (/d)':9s} | {'WR% [CI]':17s} | {'TP/SL':7s} | {'PF':4s} | {'TR':4s} | {'OOS':4s} | {'TotR':6s} | {'DD':5s} | {'PnL(1k)'}")
    print("-" * 116)
    for nm in names:
        trs = res[nm]
        sa = calc_stats(trs, len(dates))
        st = calc_stats([x for x in trs if not x["oos"]], tr_d)
        so = calc_stats([x for x in trs if x["oos"]], oo_d)
        report[nm] = {"all": sa, "train": st, "oos": so}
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
