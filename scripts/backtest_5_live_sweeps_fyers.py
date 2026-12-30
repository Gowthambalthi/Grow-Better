"""Backtest all 5 live Liquidity Sweep engines on cached Fyers 30D 1m data.

Covers 220 F&O symbols across all cached sessions (including today 2026-12-29).
Realistic Zerodha/NSE MIS friction: 0.06% round-trip (MIS_COST = 0.0006).
Reports Win Rate with 95% Wilson CI, Profit Factor, Expectancy E(R) with 95% CI,
and per-day call count.
R-multiple definition: R = Net PnL / Initial Cash Risk.
"""

import json
import math
import pickle
import warnings
from collections import defaultdict

warnings.filterwarnings("ignore")

MIS_COST = 0.0006
CAPITAL_RISK = 1000.0  # Rs 1,000 fixed risk per trade for cash PnL display
CACHE_PATH = "data/fyers_30d_1m_cache.pkl"
OUT_PATH = "data/fyers_5_live_sweeps_report.json"


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n == 0:
        return (0.0, 0.0)
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / denom
    return (max(0.0, center - half) * 100.0, min(1.0, center + half) * 100.0)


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


def load_cache():
    with open(CACHE_PATH, "rb") as f:
        raw = pickle.load(f)
    data = {}
    all_dates = set()
    for sym, df in raw.items():
        if not hasattr(df, "index") or len(df) == 0:
            continue
        ds = df.index.strftime("%Y-%m-%d").to_numpy()
        ts = df.index.strftime("%H:%M").to_numpy()
        op = df["open"].to_numpy(dtype=float)
        hi = df["high"].to_numpy(dtype=float)
        lo = df["low"].to_numpy(dtype=float)
        cl = df["close"].to_numpy(dtype=float)
        vo = df["volume"].to_numpy(dtype=float)
        dmap = defaultdict(list)
        for i in range(len(ds)):
            d = str(ds[i])
            dmap[d].append((str(ts[i]), float(op[i]), float(hi[i]), float(lo[i]), float(cl[i]), float(vo[i])))
            all_dates.add(d)
        data[sym] = dict(dmap)
    return data, sorted(all_dates)


def _norm_bars(bars):
    out = []
    if bars is None:
        return out
    # pandas DataFrame
    if hasattr(bars, "iterrows"):
        if len(bars) == 0:
            return out
        cols = [c.lower() for c in bars.columns]
        has_time = "time" in cols or "hhmm" in cols
        for idx, row in bars.iterrows():
            if has_time:
                t = str(row.get("time", row.get("hhmm", "")))[:5]
            else:
                ts = str(idx)
                t = ts[11:16] if len(ts) >= 16 else ts[:5]
            o = float(row.iloc[0] if "open" not in bars.columns else row["open"])
            h = float(row.iloc[1] if "high" not in bars.columns else row["high"])
            l = float(row.iloc[2] if "low" not in bars.columns else row["low"])
            c = float(row.iloc[3] if "close" not in bars.columns else row["close"])
            v = float(row.iloc[4] if "volume" not in bars.columns else row["volume"])
            out.append((t, o, h, l, c, v))
    elif isinstance(bars, dict):
        for t in sorted(bars.keys()):
            b = bars[t]
            if isinstance(b, (list, tuple)) and len(b) >= 5:
                out.append((str(t)[:5], float(b[0]), float(b[1]), float(b[2]), float(b[3]), float(b[4])))
    elif isinstance(bars, list):
        for b in bars:
            if isinstance(b, (list, tuple)) and len(b) >= 6:
                t = str(b[0])
                t = t[11:16] if len(t) >= 16 else t[:5]
                out.append((t, float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5])))
            elif isinstance(b, dict):
                t = str(b.get("time") or b.get("t") or "")
                t = t[11:16] if len(t) >= 16 else t[:5]
                out.append((t, float(b["o"]), float(b["h"]), float(b["l"]), float(b["c"]), float(b["v"])))
    out.sort(key=lambda x: x[0])
    return out


def agg_tf(m1_bars, step):
    buckets = {}
    for t, o, h, l, c, v in m1_bars:
        if len(t) < 5 or ":" not in t:
            continue
        hh, mm = int(t[:2]), int(t[3:5])
        tot = hh * 60 + mm
        if tot < 9 * 60 + 15 or tot >= 15 * 60 + 30:
            continue
        b0 = tot - ((tot - (9 * 60 + 15)) % step)
        bl = f"{b0 // 60:02d}:{b0 % 60:02d}"
        if bl not in buckets:
            buckets[bl] = [o, h, l, c, v]
        else:
            bk = buckets[bl]
            if h > bk[1]:
                bk[1] = h
            if l < bk[2]:
                bk[2] = l
            bk[3] = c
            bk[4] += v
    return buckets


def find_eqh_10d(prior_highs, tol=0.003):
    """Unbroken 10-day equal-high ceiling: >=2 highs within 0.3% and max <= cluster_hi * 1.003."""
    if len(prior_highs) < 10:
        return 0.0
    w = prior_highs[-10:]
    mx = max(w)
    best = 0.0
    for i in range(len(w)):
        hi = w[i]
        if hi <= 0:
            continue
        cluster = [x for x in w if abs(x - hi) / hi <= tol]
        if len(cluster) >= 2:
            c_hi = max(cluster)
            if mx <= c_hi * (1.0 + tol) and c_hi > best:
                best = c_hi
    return best


def simulate_short(m1_bars, entry_t, ep, sl, tgt, eod="15:25"):
    risk = sl - ep
    if risk <= 0 or ep <= 0:
        return None
    exit_p = ep
    outcome = "EOD_1525"
    started = False
    for t, o, h, l, c, v in m1_bars:
        if t < entry_t:
            continue
        if not started:
            started = True
            continue
        if t > eod:
            break
        exit_p = c
        if h >= sl:
            exit_p = sl
            outcome = "SL"
            break
        if l <= tgt:
            exit_p = tgt
            outcome = "TP"
            break
    gross_ret = (ep - exit_p) / ep
    net_ret = gross_ret - MIS_COST
    r_mult = (net_ret * ep) / risk
    return {
        "entry": round(ep, 2),
        "sl": round(sl, 2),
        "tgt": round(tgt, 2),
        "exit": round(exit_p, 2),
        "outcome": outcome,
        "net_ret_pct": round(net_ret * 100.0, 3),
        "r": round(r_mult, 3),
        "pnl": round(r_mult * CAPITAL_RISK, 2),
    }


def main():
    data, dates = load_cache()
    print(f"Loaded {len(data)} symbols across {len(dates)} sessions: {dates[0]} -> {dates[-1]}")

    # Precompute daily OHLC, 5m, 15m per sym/date
    daily = defaultdict(dict)
    m5_map = defaultdict(dict)
    m15_map = defaultdict(dict)
    m1_by_t = defaultdict(dict)
    for sym, dmap in data.items():
        for d in dates:
            bars = dmap.get(d)
            if not bars:
                continue
            dh = max(b[2] for b in bars)
            dl = min(b[3] for b in bars)
            do = bars[0][1]
            dc = bars[-1][4]
            daily[sym][d] = (do, dh, dl, dc)
            m5_map[sym][d] = agg_tf(bars, 5)
            m15_map[sym][d] = agg_tf(bars, 15)
            m1_by_t[sym][d] = bars

    strategies = [
        "intraday_15m_pure_liq_sweep",
        "intraday_eqh_10d_unbroken_sweep",
        "intraday_pdh_orb_ds_0930",
        "intraday_pdh_orb_ds_1000",
        "intraday_5m_sweep_reclaim_125r",
    ]
    trades = {s: [] for s in strategies}
    traded_today = set()

    # Rolling 20-bar volume baselines per sym/time
    vol15_hist = defaultdict(lambda: defaultdict(list))
    vol5_hist = defaultdict(lambda: defaultdict(list))

    for di, d in enumerate(dates):
        # Prior-day breadth & daily levels
        if di >= 1:
            # Build morning breadth up to each 15m bar for bull-day guard
            for sym in data:
                if d not in daily[sym] or di < 1:
                    continue
                prior_dates = [pd for pd in dates[:di] if pd in daily[sym]]
                if not prior_dates:
                    continue
                prev_d = prior_dates[-1]
                po, ph, pl, pc = daily[sym][prev_d]
                pdh = ph
                prev_prev_c = daily[sym][prior_dates[-2]][3] if len(prior_dates) >= 2 else po
                pd_ret = ((pc - prev_prev_c) / prev_prev_c * 100.0) if prev_prev_c > 0 else 0.0
                if pd_ret > 1.5:
                    continue
                # ATR15 approx from prior day range / 5
                trs = []
                for pdd in prior_dates[-10:]:
                    _, h0, l0, _ = daily[sym][pdd]
                    trs.append(h0 - l0)
                atr15 = (sum(trs) / len(trs)) / 5.0 if trs else 0.0
                atr5 = atr15 / 3.0
                if atr15 <= 0:
                    continue
                prior_highs = [daily[sym][pdd][1] for pdd in prior_dates]
                eqh_10d = find_eqh_10d(prior_highs)

                b15 = m15_map[sym][d]
                b5 = m5_map[sym][d]
                m1 = m1_by_t[sym][d]
                m1_idx = {b[0]: b for b in m1}
                orb = b15.get("09:15")
                orb_hi = orb[1] if orb else 0.0

                # 15m strategies
                prior_hi_15 = 0.0
                for t in sorted(b15.keys()):
                    o, h, l, c, v = b15[t]
                    hh, mm = int(t[:2]), int(t[3:5])
                    end_v = hh * 60 + mm + 15
                    vh = vol15_hist[sym][t]
                    vbase = (sum(vh[-20:]) / len(vh[-20:])) if vh else 0.0
                    vr = (v / vbase) if vbase > 0 else 0.0
                    rng = h - l
                    hi_w = ((h - max(o, c)) / rng) if rng > 0 else 0.0

                    if "09:30" <= t <= "11:30" and end_v <= 11 * 60 + 45 and 0 < vr <= 20.0:
                        # Breadth at bar t
                        b_up = b_tot = 0
                        for osym in data:
                            ob = m15_map[osym].get(d)
                            if not ob or "09:15" not in ob or t not in ob:
                                continue
                            o915 = ob["09:15"][0]
                            ct = ob[t][3]
                            if o915 > 0 and ct > 0:
                                b_tot += 1
                                if ct > o915:
                                    b_up += 1
                        mkt_bull = (b_tot >= 100 and (b_up / b_tot * 100.0) > 55.0)
                        if not mkt_bull:
                            # 1m red confirmation in [end_v, end_v+1]
                            conf = None
                            for dm in (0, 1):
                                cm = end_v + dm
                                clbl = f"{cm // 60:02d}:{cm % 60:02d}"
                                mb = m1_idx.get(clbl)
                                if mb and mb[4] < mb[1]:
                                    conf = (clbl, mb[4])
                                    break

                            # 1. Pure Liquidity Sweep
                            sid = "intraday_15m_pure_liq_sweep"
                            if ((d, sid, sym) not in traded_today and end_v <= 11 * 60 + 30
                                    and prior_hi_15 < pdh and vr >= 2.0 and h > pdh and c < pdh
                                    and hi_w >= 0.70 and (h - pdh) >= 0.15 * atr15
                                    and conf and conf[1] < pdh):
                                ep = conf[1]
                                sl = h + 0.5 * atr15
                                rp = (sl - ep) / ep
                                if 0.005 <= rp <= 0.035:
                                    tgt = ep - max(2.0 * (sl - ep), ep * 0.010)
                                    res = simulate_short(m1, conf[0], ep, sl, tgt)
                                    if res:
                                        res.update({"date": d, "sym": sym, "t": t, "vr": round(vr, 2)})
                                        trades[sid].append(res)
                                        traded_today.add((d, sid, sym))

                            # 2. EQH 10D Unbroken
                            sid = "intraday_eqh_10d_unbroken_sweep"
                            if ((d, sid, sym) not in traded_today and eqh_10d > 0
                                    and end_v <= 11 * 60 + 30
                                    and prior_hi_15 < eqh_10d and vr >= 1.5 and h > eqh_10d and c < eqh_10d
                                    and hi_w >= 0.70 and (h - eqh_10d) >= 0.15 * atr15
                                    and conf and conf[1] < eqh_10d):
                                ep = conf[1]
                                sl = h + 0.5 * atr15
                                rp = (sl - ep) / ep
                                if 0.005 <= rp <= 0.035:
                                    tgt = ep - max(2.0 * (sl - ep), ep * 0.010)
                                    res = simulate_short(m1, conf[0], ep, sl, tgt)
                                    if res:
                                        res.update({"date": d, "sym": sym, "t": t, "vr": round(vr, 2)})
                                        trades[sid].append(res)
                                        traded_today.add((d, sid, sym))

                            # 3 & 4. PDH+ORB Double-Sweep
                            if orb_hi > 0 and pdh > 0 and abs(pdh - orb_hi) / pdh <= 0.008 and vr >= 1.5:
                                ds_hi = max(pdh, orb_hi)
                                ds_lo = min(pdh, orb_hi)
                                if h > ds_hi and c < ds_lo and conf and conf[1] < ds_lo:
                                    for sid, t_lo, t_hi, mw in (
                                        ("intraday_pdh_orb_ds_0930", "09:30", "09:59", 0.60),
                                        ("intraday_pdh_orb_ds_1000", "10:00", "11:30", 0.70),
                                    ):
                                        if (d, sid, sym) in traded_today or not (t_lo <= t <= t_hi) or hi_w < mw:
                                            continue
                                        ep = conf[1]
                                        sl = h + 0.5 * atr15
                                        rp = (sl - ep) / ep
                                        if 0.005 <= rp <= 0.035:
                                            tgt = ep - max(2.0 * (sl - ep), ep * 0.010)
                                            res = simulate_short(m1, conf[0], ep, sl, tgt)
                                            if res:
                                                res.update({"date": d, "sym": sym, "t": t, "vr": round(vr, 2)})
                                                trades[sid].append(res)
                                                traded_today.add((d, sid, sym))

                    if h > prior_hi_15:
                        prior_hi_15 = h

                # 5. 5m Liquidity Sweep (3-bar reclaim, 1.25R)
                sid = "intraday_5m_sweep_reclaim_125r"
                s5_keys = sorted(b5.keys())
                for i5, t5 in enumerate(s5_keys):
                    o5, h5, l5, c5, v5 = b5[t5]
                    hh5, mm5 = int(t5[:2]), int(t5[3:5])
                    end_v5 = hh5 * 60 + mm5 + 5
                    if not (570 <= end_v5 <= 690):
                        continue
                    if (d, sid, sym) in traded_today:
                        break
                    if not (c5 < pdh and c5 < o5):
                        continue
                    # Breadth at enclosing 15m bar
                    t15_encl = f"{((hh5 * 60 + mm5) - ((hh5 * 60 + mm5 - 555) % 15)) // 60:02d}:{((hh5 * 60 + mm5) - ((hh5 * 60 + mm5 - 555) % 15)) % 60:02d}"
                    b_up = b_tot = 0
                    for osym in data:
                        ob = m15_map[osym].get(d)
                        if not ob or "09:15" not in ob or t15_encl not in ob:
                            continue
                        o915 = ob["09:15"][0]
                        ct = ob[t15_encl][3]
                        if o915 > 0 and ct > 0:
                            b_tot += 1
                            if ct > o915:
                                b_up += 1
                    if b_tot >= 100 and (b_up / b_tot * 100.0) > 55.0:
                        continue
                    # Ensure no bar earlier than i5-2 touched pdh
                    win_start = max(0, i5 - 2)
                    if any(b5[s5_keys[k]][1] >= pdh for k in range(0, win_start)):
                        continue
                    poke_idx = None
                    for k in range(win_start, i5 + 1):
                        if b5[s5_keys[k]][1] > pdh:
                            poke_idx = k
                            break
                    if poke_idx is None:
                        continue
                    seg_keys = s5_keys[poke_idx:i5 + 1]
                    sw_o = b5[seg_keys[0]][0]
                    sw_hi = max(b5[k][1] for k in seg_keys)
                    sw_lo = min(b5[k][2] for k in seg_keys)
                    sw_rng = sw_hi - sw_lo
                    pierce = sw_hi - pdh
                    comb_w = ((sw_hi - max(sw_o, c5)) / sw_rng) if sw_rng > 0 else 0.0
                    max_vr = 0.0
                    for sk in seg_keys:
                        vh5 = vol5_hist[sym][sk]
                        vb5 = (sum(vh5[-20:]) / len(vh5[-20:])) if vh5 else 0.0
                        if vb5 > 0:
                            max_vr = max(max_vr, b5[sk][4] / vb5)
                    if comb_w >= 0.70 and pierce >= 0.15 * atr5 and 2.0 <= max_vr <= 20.0:
                        ep = c5
                        sl = sw_hi + 0.75 * atr5
                        rp = (sl - ep) / ep
                        if 0.005 <= rp <= 0.035:
                            tgt = ep - 1.25 * (sl - ep)
                            res = simulate_short(m1, t5, ep, sl, tgt)
                            if res:
                                res.update({"date": d, "sym": sym, "t": t5, "vr": round(max_vr, 2)})
                                trades[sid].append(res)
                                traded_today.add((d, sid, sym))

        # Update rolling volume histories after session
        for sym in data:
            for t, vals in m15_map[sym].get(d, {}).items():
                vol15_hist[sym][t].append(vals[4])
            for t, vals in m5_map[sym].get(d, {}).items():
                vol5_hist[sym][t].append(vals[4])

    eff_days = max(1, len(dates) - 1)
    summary = {}
    print(f"\n=== 5 LIVE LIQUIDITY SWEEP ENGINES (Fyers {len(dates)} sessions, {eff_days} active, MIS_COST=0.06%) ===")
    for sid in strategies:
        tr = trades[sid]
        n = len(tr)
        wins = sum(1 for x in tr if x["r"] > 0)
        wr = (wins / n * 100.0) if n else 0.0
        wlo, whi = wilson_ci(wins, n)
        gp = sum(x["pnl"] for x in tr if x["pnl"] > 0)
        gl = abs(sum(x["pnl"] for x in tr if x["pnl"] <= 0))
        pf = (gp / gl) if gl > 0 else (99.0 if gp > 0 else 0.0)
        er, er_lo, er_hi = mean_ci([x["r"] for x in tr])
        net_pnl = sum(x["pnl"] for x in tr)
        summary[sid] = {
            "n": n, "per_day": round(n / eff_days, 2),
            "wins": wins, "wr_pct": round(wr, 1),
            "wr_ci95": [round(wlo, 1), round(whi, 1)],
            "pf": round(pf, 2),
            "er": round(er, 3), "er_ci95": [round(er_lo, 3), round(er_hi, 3)],
            "net_pnl": round(net_pnl, 2),
            "today_2026_12_29": [x for x in tr if x["date"] == "2026-12-29"],
        }
        print(
            f"  {sid:34s} | n={n:3d} ({n/eff_days:.2f}/d) | WR={wr:5.1f}% [{wlo:.1f}-{whi:.1f}] | "
            f"PF={pf:4.2f} | E(R)={er:+.3f} [{er_lo:+.3f},{er_hi:+.3f}] | Net=Rs {net_pnl:+.0f} | today={len(summary[sid]['today_2026_12_29'])}"
        )

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump({"dates": dates, "symbols": len(data), "summary": summary, "trades": trades}, f, indent=2)
    print(f"\nSaved report to {OUT_PATH}")


if __name__ == "__main__":
    main()
