"""Genuine backtest of Liquidity Sweep + Inverse Fair Value Gap (iFVG) SHORT setups.

Definition (zero look-ahead):
- Bullish FVG formed within the last K bars on the push up: bar[j].low > bar[j-2].high
  -> zone [gap_lo = bar[j-2].high, gap_hi = bar[j].low]
- Liquidity sweep: a recent bar (within [j..i]) poked above PDH (or 3D High)
- iFVG Inversion: bar[i] closes strictly BELOW gap_lo (turning bullish FVG into bearish iFVG)
  and closes below the swept level (PDH / 3D High)

Tests:
1. Full 998 NSE stocks x 138 sessions (data/ohlcv_15m/*.json) — Train (<Jul 1) vs OOS (>=Jul 1)
2. Fyers 30D 1m cache (220 F&O symbols) — 5m Sweep + 5m iFVG

Friction: MIS_COST = 0.0006 (0.06% round-trip).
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
OUT_PATH = "data/sweep_ifvg_report.json"


def wilson_ci(wins, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = wins / n
    d = 1.0 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / d
    return (max(0.0, c - h) * 100.0, min(1.0, c + h) * 100.0)


def sim_short(bs, idx, ep, sl, tgt):
    risk = sl - ep
    if risk <= 0 or ep <= 0:
        return None
    exit_p = bs[-1][4]
    out = "EOD"
    for j in range(idx + 1, len(bs)):
        _, _, h2, l2, c2, _ = bs[j]
        if h2 >= sl:
            exit_p = sl
            out = "SL"
            break
        if l2 <= tgt:
            exit_p = tgt
            out = "TP"
            break
    net = (ep - exit_p) / ep - MIS_COST
    return out, (net * ep) / risk


def stats(trs, days):
    n = len(trs)
    if n == 0:
        return {"n": 0, "per_d": 0.0, "wr": 0.0, "ci": [0, 0], "tp": 0, "sl": 0, "pf": 0.0, "er": 0.0, "tot_r": 0.0, "pnl": 0, "dd": 0.0}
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
        if eq > pk:
            pk = eq
        if pk - eq > dd:
            dd = pk - eq
    return {
        "n": n, "per_d": round(n / max(1, days), 2),
        "wr": round(w / n * 100.0, 1), "ci": [round(wl, 1), round(wh, 1)],
        "tp": tp, "sl": sl, "pf": round(pf, 2),
        "er": round(tot / n, 3), "tot_r": round(tot, 2),
        "pnl": round(tot * CAPITAL_RISK), "dd": round(dd, 1),
    }


def run_15m():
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
                    if "09:30" <= t <= "13:30":
                        b_tot[(d, t)] += 1
                        if c > o0:
                            b_up[(d, t)] += 1
        per_sym[sym] = dict(dm)

    dates = sorted(all_dates)
    tr_d = sum(1 for d in dates if d < SPLIT_DATE)
    oo_d = sum(1 for d in dates if d >= SPLIT_DATE)
    breadth = {k: (b_up[k] / b_tot[k] * 100.0) if b_tot[k] >= 100 else 50.0 for k in b_tot}

    configs = [
        ("15m_PDH_iFVG_125R", "PDH", 1.25, 0.0, False),
        ("15m_PDH_iFVG_150R", "PDH", 1.50, 0.0, False),
        ("15m_PDH_iFVG_200R", "PDH", 2.00, 0.0, False),
        ("15m_PDH_iFVG_RV15_Br55_150R", "PDH", 1.50, 1.5, True),
        ("15m_PDH_iFVG_RV20_Br55_150R", "PDH", 1.50, 2.0, True),
        ("15m_H3_iFVG_RV15_Br55_150R", "H3", 1.50, 1.5, True),
    ]
    res = {c[0]: [] for c in configs}

    for sym, dm in per_sym.items():
        sd = sorted(dm.keys())
        if len(sd) < 4:
            continue
        d_hi = {d: max(x[2] for x in dm[d]) for d in sd}
        d_cl = {d: dm[d][-1][4] for d in sd}
        prev_c = None
        atr = None
        trb = []
        vb = []

        for di, d in enumerate(sd):
            bs = dm[d]
            pdh = d_hi[sd[di - 1]] if di >= 1 else 0.0
            h3 = max(d_hi[sd[k]] for k in range(di - 3, di)) if di >= 3 else 0.0
            pd_ret = ((d_cl[sd[di - 1]] - d_cl[sd[di - 2]]) / d_cl[sd[di - 2]] * 100.0) if di >= 2 and d_cl[sd[di - 2]] > 0 else 0.0
            active_fvgs = []  # list of (created_idx, gap_lo, gap_hi, swept_hi_since)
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

                # Detect new bullish FVG on bar idx: bar[idx].low > bar[idx-2].high
                if idx >= 2 and l > bs[idx - 2][2]:
                    gap_lo = bs[idx - 2][2]
                    gap_hi = l
                    if atr and (gap_hi - gap_lo) >= 0.15 * atr:
                        sw_hi = max(bs[idx - 2][2], bs[idx - 1][2], h)
                        active_fvgs.append([idx, gap_lo, gap_hi, sw_hi])

                # Keep only fresh FVGs (<= 8 bars old)
                new_fvgs = []
                inv_fvg = None
                for f_item in active_fvgs:
                    ci, glo, ghi, shi = f_item
                    if idx - ci > 8:
                        continue
                    if h > shi:
                        shi = h
                        f_item[3] = shi
                    if idx > ci and c < glo and c < o:
                        if inv_fvg is None or shi > inv_fvg[3]:
                            inv_fvg = f_item
                    else:
                        new_fvgs.append(f_item)
                active_fvgs = new_fvgs

                if di < 3 or not atr or atr <= 0 or inv_fvg is None or not ("09:45" <= t <= "13:30"):
                    continue
                if vr > 20.0:
                    continue
                _, glo, ghi, sw_hi = inv_fvg
                br = breadth.get((d, t), 50.0)
                for nm, lvl_kind, rt, min_vr, use_br in configs:
                    if nm in taken:
                        continue
                    lvl = pdh if lvl_kind == "PDH" else h3
                    if lvl <= 0 or not (sw_hi > lvl and c < lvl):
                        continue
                    if vr < min_vr:
                        continue
                    if use_br and (br > 55.0 or pd_ret > 1.5):
                        continue
                    sl = sw_hi + 0.35 * atr
                    rp = (sl - c) / c if c > 0 else 0.0
                    if not (0.004 <= rp <= 0.035) or sl <= c:
                        continue
                    tgt = c - max(rt * (sl - c), c * 0.006)
                    out, rm = sim_short(bs, idx, c, sl, tgt)
                    res[nm].append({"d": d, "t": t, "sym": sym, "oos": d >= SPLIT_DATE, "out": out, "r": rm})
                    taken.add(nm)

    print(f"\n=== 15m LIQUIDITY SWEEP + iFVG (998 NSE x {len(dates)} sessions | Train={tr_d}d | OOS={oo_d}d | MIS_COST=0.06%) ===")
    out_15 = {}
    for nm, *_ in configs:
        trs = res[nm]
        sa = stats(trs, len(dates))
        st = stats([x for x in trs if not x["oos"]], tr_d)
        so = stats([x for x in trs if x["oos"]], oo_d)
        out_15[nm] = {"all": sa, "train": st, "oos": so}
        print(
            f"  {nm:28s} | n={sa['n']:4d} ({sa['per_d']:4.2f}/d) | WR={sa['wr']:5.1f}% {sa['ci']} | "
            f"TP={sa['tp']:3d} SL={sa['sl']:3d} | PF={sa['pf']:4.2f} (TR {st['pf']:4.2f} / OOS {so['pf']:4.2f}) | "
            f"TotR={sa['tot_r']:+6.1f} | DD={sa['dd']:5.1f}R | Rs {sa['pnl']:+7.0f}"
        )
    return out_15


def run_5m_fyers():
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

    def agg5(m1):
        b = {}
        for t, o, h, l, c, v in m1:
            tot = int(t[:2]) * 60 + int(t[3:5])
            if tot < 555 or tot >= 930:
                continue
            b0 = tot - ((tot - 555) % 5)
            bl = f"{b0 // 60:02d}:{b0 % 60:02d}"
            if bl not in b:
                b[bl] = [o, h, l, c, v]
            else:
                bk = b[bl]
                bk[1] = max(bk[1], h)
                bk[2] = min(bk[2], l)
                bk[3] = c
                bk[4] += v
        return [(k, *b[k]) for k in sorted(b.keys())]

    cfgs = [
        ("5m_PDH_iFVG_125R", 1.25, 0.0),
        ("5m_PDH_iFVG_150R", 1.50, 0.0),
        ("5m_PDH_iFVG_RV15_125R", 1.25, 1.5),
        ("5m_PDH_iFVG_RV20_125R", 1.25, 2.0),
    ]
    res = {c[0]: [] for c in cfgs}
    for sym, dm in data.items():
        sd = sorted(dm.keys())
        d_hi = {d: max(x[2] for x in dm[d]) for d in sd}
        prev_c = None
        atr5 = None
        trb = []
        vb = []
        for di, d in enumerate(sd):
            bs = agg5(dm[d])
            pdh = d_hi[sd[di - 1]] if di >= 1 else 0.0
            active_fvgs = []
            taken = set()
            for idx, (t, o, h, l, c, v) in enumerate(bs):
                tr = (h - l) if prev_c is None else max(h - l, abs(h - prev_c), abs(l - prev_c))
                if atr5 is None:
                    trb.append(tr)
                    if len(trb) == 14:
                        atr5 = sum(trb) / 14.0
                else:
                    atr5 = (atr5 * 13.0 + tr) / 14.0
                prev_c = c
                vr = (v / (sum(vb[-20:]) / len(vb[-20:]))) if len(vb) >= 20 and sum(vb[-20:]) > 0 else 0.0
                vb.append(v)
                if idx >= 2 and l > bs[idx - 2][2]:
                    glo, ghi = bs[idx - 2][2], l
                    if atr5 and (ghi - glo) >= 0.20 * atr5:
                        active_fvgs.append([idx, glo, ghi, max(bs[idx - 2][2], bs[idx - 1][2], h)])
                nf = []
                inv = None
                for fi in active_fvgs:
                    ci, glo, ghi, shi = fi
                    if idx - ci > 10:
                        continue
                    if h > shi:
                        shi = h
                        fi[3] = shi
                    if idx > ci and c < glo and c < o:
                        if inv is None or shi > inv[3]:
                            inv = fi
                    else:
                        nf.append(fi)
                active_fvgs = nf
                if di < 1 or not atr5 or inv is None or not ("09:30" <= t <= "11:30") or vr > 20.0:
                    continue
                _, glo, ghi, sw_hi = inv
                if not (sw_hi > pdh and c < pdh):
                    continue
                for nm, rt, min_vr in cfgs:
                    if nm in taken or vr < min_vr:
                        continue
                    sl = sw_hi + 0.5 * atr5
                    rp = (sl - c) / c if c > 0 else 0.0
                    if not (0.004 <= rp <= 0.035) or sl <= c:
                        continue
                    tgt = c - rt * (sl - c)
                    out, rm = sim_short(bs, idx, c, sl, tgt)
                    res[nm].append({"d": d, "t": t, "sym": sym, "out": out, "r": rm})
                    taken.add(nm)

    print(f"\n=== 5m LIQUIDITY SWEEP + 5m iFVG (Fyers 220 F&O x {len(dates)-1} active days | MIS_COST=0.06%) ===")
    out_5 = {}
    for nm, *_ in cfgs:
        sa = stats(res[nm], max(1, len(dates) - 1))
        out_5[nm] = sa
        print(
            f"  {nm:26s} | n={sa['n']:3d} ({sa['per_d']:4.2f}/d) | WR={sa['wr']:5.1f}% {sa['ci']} | "
            f"TP={sa['tp']:2d} SL={sa['sl']:2d} | PF={sa['pf']:4.2f} | TotR={sa['tot_r']:+6.1f} | DD={sa['dd']:4.1f}R | Rs {sa['pnl']:+7.0f}"
        )
    return out_5


if __name__ == "__main__":
    r15 = run_15m()
    r5 = run_5m_fyers()
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump({"15m": r15, "5m_fyers": r5}, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")
