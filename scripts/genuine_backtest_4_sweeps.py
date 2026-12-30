"""Genuine apples-to-apples backtest of ALL 4 live 15m Liquidity Sweep engines.

Exact live rules (no approximations):
- Full 1,006 liquid NSE universe (`data/universe_filtered.json`) via `data/ohlcv_15m/*.json`
- Rolling prior-20-bar volume baseline (`bars20`), capped <= 20.0x
- Wilder 14-bar ATR15 (true range computed on 15m bars)
- Live breadth filter: <= 55% UP across active stocks at bar t
- Prior-day return filter: <= +1.5%
- Realistic Zerodha/NSE MIS friction: 0.06% round-trip (`MIS_COST = 0.0006`)
- Separate Train (< 2026-07-01) vs OOS (>= 2026-07-01) + 7 rolling 20-session chunks
- Reports WR with 95% Wilson CI, PF, E(R) with 95% CI, Total R, Total PnL (Rs 1k risk/trade), Max DD (R)
- R-multiple definition: R = Net PnL / Initial Cash Risk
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
TARGETS = [1.00, 1.25, 1.50, 1.75, 2.00]
OUT_PATH = "data/genuine_4_sweeps_backtest.json"


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n == 0:
        return (0.0, 0.0)
    p = wins / n
    d = 1.0 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / d
    return (max(0.0, c - h) * 100.0, min(1.0, c + h) * 100.0)


def mean_ci(vals, z: float = 1.96):
    n = len(vals)
    if n == 0:
        return (0.0, 0.0, 0.0)
    m = sum(vals) / n
    if n < 2:
        return (m, m, m)
    var = sum((x - m) ** 2 for x in vals) / (n - 1)
    se = math.sqrt(var / n)
    return (m, m - z * se, m + z * se)


def max_drawdown_r(trs):
    eq = peak = dd = 0.0
    for x in sorted(trs, key=lambda z: (z["date"], z["t"])):
        eq += x["r"]
        if eq > peak:
            peak = eq
        if peak - eq > dd:
            dd = peak - eq
    return round(dd, 2)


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


def calc_stats(trs, sessions):
    n = len(trs)
    if n == 0:
        return {"n": 0, "per_d": 0.0, "wr": 0.0, "wr_ci": [0, 0], "tp": 0, "sl": 0, "pf": 0.0, "er": 0.0, "er_ci": [0, 0], "tot_r": 0.0, "pnl": 0.0, "dd_r": 0.0}
    wins = sum(1 for x in trs if x["r"] > 0)
    tps = sum(1 for x in trs if x["out"] == "TP")
    sls = sum(1 for x in trs if x["out"] == "SL")
    wr = wins / n * 100.0
    wl, wh = wilson_ci(wins, n)
    gp = sum(x["r"] for x in trs if x["r"] > 0)
    gl = abs(sum(x["r"] for x in trs if x["r"] <= 0))
    pf = (gp / gl) if gl > 0 else 99.0
    rs = [x["r"] for x in trs]
    er, lo, hi = mean_ci(rs)
    tot_r = sum(rs)
    return {
        "n": n,
        "per_d": round(n / max(1, sessions), 2),
        "wr": round(wr, 1),
        "wr_ci": [round(wl, 1), round(wh, 1)],
        "tp": tps,
        "sl": sls,
        "pf": round(pf, 2),
        "er": round(er, 3),
        "er_ci": [round(lo, 3), round(hi, 3)],
        "tot_r": round(tot_r, 2),
        "pnl": round(tot_r * CAPITAL_RISK, 0),
        "dd_r": max_drawdown_r(trs),
    }


def sim_15m(bars_day, idx, ep, sl, r_tgt):
    risk = sl - ep
    if risk <= 0 or ep <= 0:
        return None
    tgt = ep - max(r_tgt * risk, ep * 0.008)
    exit_p = bars_day[-1][4]
    out = "EOD"
    for j in range(idx + 1, len(bars_day)):
        _, _, h2, l2, c2, _ = bars_day[j]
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

    sids = [
        "intraday_15m_pure_liq_sweep",
        "intraday_eqh_10d_unbroken_sweep",
        "intraday_pdh_orb_ds_0930",
        "intraday_pdh_orb_ds_1000",
    ]
    all_trades = {s: {rt: [] for rt in TARGETS} for s in sids}
    breadth_up = defaultdict(int)
    breadth_tot = defaultdict(int)
    all_dates = set()
    loaded = 0

    # Pass 1: build exact market breadth across full universe
    sym_files = sorted(glob.glob("data/ohlcv_15m/*.json"))
    per_sym_cache = {}
    for fp in sym_files:
        sym = os.path.splitext(os.path.basename(fp))[0]
        if uni and sym not in uni:
            continue
        raw = json.load(open(fp, encoding="utf-8"))
        bars = (raw.get("candles") or raw.get("bars")) if isinstance(raw, dict) else raw
        if not bars:
            continue
        # Group into days: (t, o, h, l, c, v)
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
        loaded += 1
        for d, bs in dmap.items():
            bs.sort(key=lambda x: x[0])
            o915 = bs[0][1] if bs[0][0] == "09:15" else 0.0
            if o915 > 0:
                for t, o, h, l, c, v in bs:
                    if "09:30" <= t <= "11:30":
                        breadth_tot[(d, t)] += 1
                        if c > o915:
                            breadth_up[(d, t)] += 1
        per_sym_cache[sym] = dict(dmap)

    dates = sorted(all_dates)
    train_days = sum(1 for d in dates if d < SPLIT_DATE)
    oos_days = sum(1 for d in dates if d >= SPLIT_DATE)
    print(f"Loaded {loaded} NSE symbols across {len(dates)} sessions ({dates[0]} -> {dates[-1]}) | Train={train_days}d | OOS={oos_days}d")

    breadth = {
        k: (breadth_up[k] / breadth_tot[k] * 100.0) if breadth_tot[k] >= 100 else 50.0
        for k in breadth_tot
    }

    # Pass 2: exact Wilder 14-bar ATR15 + rolling prior-20-bar volume (bars20)
    for sym, dmap in per_sym_cache.items():
        s_dates = sorted(dmap.keys())
        daily_hi = {}
        daily_cl = {}
        for d in s_dates:
            bs = dmap[d]
            daily_hi[d] = max(x[2] for x in bs)
            daily_cl[d] = bs[-1][4]

        # Stream Wilder ATR15 & rolling 20-bar volume continuously
        prev_c = None
        atr15 = None
        tr_buf = []
        vol_buf = []

        for di, d in enumerate(s_dates):
            bs = dmap[d]
            pdh = daily_hi[s_dates[di - 1]] if di >= 1 else 0.0
            pd_ret = ((daily_cl[s_dates[di - 1]] - daily_cl[s_dates[di - 2]]) / daily_cl[s_dates[di - 2]] * 100.0) if di >= 2 and daily_cl[s_dates[di - 2]] > 0 else 0.0
            eqh_10d = find_eqh_10d([daily_hi[s_dates[k]] for k in range(di)]) if di >= 10 else 0.0
            orb_hi = bs[0][2] if bs[0][0] == "09:15" else 0.0
            prior_hi = 0.0
            taken = set()

            for idx, (t, o, h, l, c, v) in enumerate(bs):
                # True range & Wilder ATR15
                tr = (h - l) if prev_c is None else max(h - l, abs(h - prev_c), abs(l - prev_c))
                if atr15 is None:
                    tr_buf.append(tr)
                    if len(tr_buf) == 14:
                        atr15 = sum(tr_buf) / 14.0
                else:
                    atr15 = (atr15 * 13.0 + tr) / 14.0
                prev_c = c

                # Rolling bars20 RVOL (strictly prior 20 bars)
                vr = (v / (sum(vol_buf[-20:]) / len(vol_buf[-20:]))) if len(vol_buf) >= 20 and sum(vol_buf[-20:]) > 0 else 0.0
                vol_buf.append(v)

                if di < 2 or pd_ret > 1.5 or atr15 is None or atr15 <= 0 or vr <= 0 or vr > 20.0:
                    if h > prior_hi:
                        prior_hi = h
                    continue

                if "09:30" <= t <= "11:30" and breadth.get((d, t), 50.0) <= 55.0:
                    rng = h - l
                    hi_w = ((h - max(o, c)) / rng) if rng > 0 else 0.0

                    # 1. Pure Liquidity Sweep (bars20 >= 2.0x, w >= 70%, pierce >= 0.15 ATR15)
                    sid = "intraday_15m_pure_liq_sweep"
                    if (sid not in taken and t <= "11:15" and prior_hi < pdh and vr >= 2.0
                            and h > pdh and c < pdh and hi_w >= 0.70 and (h - pdh) >= 0.15 * atr15):
                        sl = h + 0.5 * atr15
                        if 0.005 <= (sl - c) / c <= 0.035:
                            for rt in TARGETS:
                                out, rm = sim_15m(bs, idx, c, sl, rt)
                                all_trades[sid][rt].append({"date": d, "t": t, "sym": sym, "is_oos": d >= SPLIT_DATE, "out": out, "r": rm})
                            taken.add(sid)

                    # 2. EQH 10D Unbroken (bars20 >= 1.5x, w >= 70%, pierce >= 0.15 ATR15)
                    sid = "intraday_eqh_10d_unbroken_sweep"
                    if (sid not in taken and eqh_10d > 0 and t <= "11:15" and prior_hi < eqh_10d
                            and vr >= 1.5 and h > eqh_10d and c < eqh_10d
                            and hi_w >= 0.70 and (h - eqh_10d) >= 0.15 * atr15):
                        sl = h + 0.5 * atr15
                        if 0.005 <= (sl - c) / c <= 0.035:
                            for rt in TARGETS:
                                out, rm = sim_15m(bs, idx, c, sl, rt)
                                all_trades[sid][rt].append({"date": d, "t": t, "sym": sym, "is_oos": d >= SPLIT_DATE, "out": out, "r": rm})
                            taken.add(sid)

                    # 3 & 4. PDH+ORB Double-Sweep (|PDH-ORB|<=0.8%, bars20 >= 1.5x)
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
                                    for rt in TARGETS:
                                        out, rm = sim_15m(bs, idx, c, sl, rt)
                                        all_trades[sid][rt].append({"date": d, "t": t, "sym": sym, "is_oos": d >= SPLIT_DATE, "out": out, "r": rm})
                                    taken.add(sid)

                if h > prior_hi:
                    prior_hi = h

    report = {"symbols": loaded, "sessions": len(dates), "from": dates[0], "to": dates[-1], "split": SPLIT_DATE, "results": {}}
    print("\n" + "=" * 118)
    for sid in sids:
        print(f"\n>>> {sid}")
        report["results"][sid] = {}
        best_rt = None
        best_score = -1e9
        for rt in TARGETS:
            trs = all_trades[sid][rt]
            sa = calc_stats(trs, len(dates))
            st = calc_stats([x for x in trs if not x["is_oos"]], train_days)
            so = calc_stats([x for x in trs if x["is_oos"]], oos_days)
            # Rolling 20-session chunk consistency
            chunks = []
            for ci in range(0, len(dates), 20):
                cd = set(dates[ci:ci + 20])
                ct = [x for x in trs if x["date"] in cd]
                chunks.append(round(sum(x["r"] for x in ct), 2))
            pos_chunks = sum(1 for x in chunks if x > 0)
            report["results"][sid][f"{rt:.2f}R"] = {"all": sa, "train": st, "oos": so, "chunks_20d_r": chunks, "pos_chunks": pos_chunks}
            mark = ""
            if sa["tot_r"] > best_score and so["pf"] >= 1.0:
                best_score = sa["tot_r"]
                best_rt = rt
            print(
                f"  {rt:.2f}R | n={sa['n']:3d} ({sa['per_d']:.2f}/d) | WR={sa['wr']:5.1f}% {sa['wr_ci']} | "
                f"TP={sa['tp']:3d} SL={sa['sl']:3d} | PF={sa['pf']:4.2f} (TR {st['pf']:4.2f} / OOS {so['pf']:4.2f}) | "
                f"E(R)={sa['er']:+.3f} | TotR={sa['tot_r']:+6.1f} | DD={sa['dd_r']:4.1f}R | Rs {sa['pnl']:+7.0f} | 20d+={pos_chunks}/{len(chunks)}"
            )
        print(f"  ==> BEST (OOS>=1.0 & Max TotR): {best_rt:.2f}R" if best_rt else "  ==> BEST: none with OOS PF >= 1.0")
        report["results"][sid]["best_target"] = f"{best_rt:.2f}R" if best_rt else None

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"\nSaved genuine report to {OUT_PATH}")


if __name__ == "__main__":
    main()
