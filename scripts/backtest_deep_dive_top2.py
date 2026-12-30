"""Deep-dive PF & OOS stability study for our Top 2 IS+OOS winners (998 NSE stocks, 138 sessions).

1. SSRN Top-5 RVOL ORB15 SHORT (EOD) — Zarattini, Barbon & Aziz (SSRN 4729284)
2. MTF 10D High Sweep (Morning 09:30-11:30, Wick >= 70%, 2.0R)

Strict 60% IS / 40% OOS split, 0.06% MIS round-trip friction.
R = Net PnL / Initial Cash Risk.
"""

import json
import math
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parent.parent
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
FNO_PATH = ROOT / "data" / "fno_underlyings.json"
DIR_15M = ROOT / "data" / "ohlcv_15m"
OUT_PATH = ROOT / "data" / "backtest_deep_dive_top2.json"
MIS_COST = 0.0006


def wilson_ci(wins: int, n: int, z: float = 1.96) -> List[float]:
    if n == 0:
        return [0.0, 0.0]
    p = wins / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    m = (z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)) / d
    return [round(max(0.0, (c - m) * 100), 2), round(min(100.0, (c + m) * 100), 2)]


def exp_ci(r_vals: List[float], z: float = 1.96) -> List[float]:
    n = len(r_vals)
    if n < 2:
        return [0.0, 0.0]
    arr = np.array(r_vals, dtype=float)
    mu = float(np.mean(arr))
    se = float(np.std(arr, ddof=1) / math.sqrt(n))
    return [round(mu - z * se, 3), round(mu + z * se, 3)]


def summarize(trades: List[Tuple[float, float]]) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"n": 0, "wr": 0.0, "wr_ci95": [0.0, 0.0], "pf": 0.0, "exp_r": 0.0, "exp_r_ci95": [0.0, 0.0], "avg_net_pct": 0.0}
    rets = [t[0] for t in trades]
    rvals = [t[1] for t in trades]
    wins = sum(1 for r in rets if r > 0)
    gw = sum(r for r in rets if r > 0)
    gl = abs(sum(r for r in rets if r < 0))
    pf = round(gw / gl, 3) if gl > 0 else 99.0
    return {
        "n": n,
        "wr": round(wins / n * 100.0, 2),
        "wr_ci95": wilson_ci(wins, n),
        "pf": pf,
        "exp_r": round(float(np.mean(rvals)), 3),
        "exp_r_ci95": exp_ci(rvals),
        "avg_net_pct": round(float(np.mean([r * 100.0 for r in rets])), 3),
    }


def sim_short(future: List[Tuple[str, float, float, float, float, float, float]], ep: float, sl: float, tgt: float = 0.0) -> Tuple[float, float]:
    ex_px = future[-1][4]
    for _, _, fh, fl, _, _, _ in future:
        if fh >= sl:
            ex_px = sl
            break
        if tgt > 0 and fl <= tgt:
            ex_px = tgt
            break
    raw_ret = (ep - ex_px) / ep
    net_ret = raw_ret - MIS_COST
    risk = max(abs(sl - ep), 1e-6)
    return (net_ret, (net_ret * ep) / risk)


def main():
    uni_raw = orjson.loads(UNIVERSE_PATH.read_bytes())
    uni = uni_raw.get("stocks") or [] if isinstance(uni_raw, dict) else uni_raw
    symbols = [u["symbol"] if isinstance(u, dict) else str(u) for u in uni]
    fno_raw = orjson.loads(FNO_PATH.read_bytes()) if FNO_PATH.exists() else []
    fno_set = set(fno_raw.get("symbols") or fno_raw if isinstance(fno_raw, dict) else fno_raw)

    s1_names = [
        "S1_Base_Top5_RVOL_SHORT_EOD",
        "S1_Top3_RVOL_SHORT_EOD",
        "S1_FNO_Only_Top5_SHORT_EOD",
        "S1_PriorDayRed_Top5_SHORT_EOD",
        "S1_Below_SMA20_Top5_SHORT_EOD",
        "S1_GapDn_Only_Top5_SHORT_EOD",
        "S1_CloseBot30_Top5_SHORT_EOD",
        "S1_Body50_Top5_SHORT_EOD",
        "S1_SL_1.0ATR_Top5_SHORT_EOD",
        "S1_SL_2.0ATR_Top5_SHORT_EOD",
        "S1_Target_3.0R_Top5_SHORT",
    ]
    s2_names = [
        "S2_Base_10D_W70_2R",
        "S2_10D_PriorDayRed_W70_2R",
        "S2_10D_Below_SMA20_W70_2R",
        "S2_10D_FNO_Only_W70_2R",
        "S2_10D_W70_2.5R",
        "S2_10D_W70_EOD",
        "S2_10D_RVOL2.5_W70_2R",
        "S2_10D_W75_2R",
        "S2_10D_DeltaNeg_W70_2R",
        "S2_10D_Skip0930_W70_2R",
        "S2_10D_CloseBelowVWAP_W70_2R",
    ]
    res: Dict[str, Dict[str, List[Tuple[float, float]]]] = {k: {"IS": [], "OOS": []} for k in (s1_names + s2_names)}
    all_dates = set()
    sym_data = []

    for sym in symbols:
        fp = DIR_15M / f"{sym}.json"
        if not fp.exists():
            continue
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles") or []
        except Exception:
            continue
        days: Dict[str, List[Tuple[str, float, float, float, float, float]]] = {}
        for b in candles:
            if not isinstance(b, (list, tuple)) or len(b) < 6:
                continue
            ts = str(b[0])
            if len(ts) < 16:
                continue
            d, hhmm = ts[:10], ts[11:16]
            if "09:15" <= hhmm <= "15:25":
                days.setdefault(d, []).append((hhmm, float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5] or 0.0)))
        if len(days) < 15:
            continue
        s_days = sorted(days.keys())
        all_dates.update(s_days)
        sym_data.append((sym, sym in fno_set, s_days, days))

    sorted_dates = sorted(all_dates)
    split_date = sorted_dates[int(len(sorted_dates) * 0.6)]

    # Daily candidates for S1 (ranked by 09:15 ORB RVOL)
    daily_cands: Dict[str, List[Tuple[Any, ...]]] = {}

    for sym, is_fno, s_days, days in sym_data:
        req_vr = 1.5 if is_fno else 2.0
        orb_vols: List[float] = []
        hist_v: List[float] = []
        hist_tr: List[float] = []
        day_h: List[float] = []
        day_o: List[float] = []
        day_c: List[float] = []
        prev_c = 0.0

        for i, d in enumerate(s_days):
            raw_bars = sorted(days[d], key=lambda x: x[0])
            cum_pv = 0.0
            cum_v = 0.0
            dbars: List[Tuple[str, float, float, float, float, float, float]] = []
            for t, o, h, l, c, v in raw_bars:
                tp = (h + l + c) / 3.0
                cum_pv += tp * v
                cum_v += v
                vw = (cum_pv / cum_v) if cum_v > 0 else c
                dbars.append((t, o, h, l, c, v, vw))

            b0 = dbars[0]
            dh = max(x[2] for x in dbars)
            do = b0[1]
            dc = dbars[-1][4]
            if i < 10:
                orb_vols.append(b0[5])
                day_h.append(dh)
                day_o.append(do)
                day_c.append(dc)
                for _, o, h, l, c, v, _ in dbars:
                    hist_v.append(v)
                    tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                    hist_tr.append(tr)
                    prev_c = c
                continue

            avg_orb_v = float(np.mean(orb_vols[-14:])) if orb_vols else 0.0
            orb_rvol = (b0[5] / avg_orb_v) if avg_orb_v > 0 else 0.0
            h10 = max(day_h[-10:])
            prev_dc = day_c[-1]
            prior_red = day_c[-1] < day_o[-1]
            sma20 = float(np.mean(day_c[-20:])) if len(day_c) >= 15 else 0.0
            below_sma20 = sma20 > 0 and prev_dc < sma20
            atr14_start = float(np.mean(hist_tr[-14:])) if len(hist_tr) >= 10 else 0.0

            orb_vols.append(b0[5])
            day_h.append(dh)
            day_o.append(do)
            day_c.append(dc)
            split_k = "OOS" if d >= split_date else "IS"

            # S1 candidate collection
            if b0[0] == "09:15" and orb_rvol >= 1.5 and atr14_start > 0 and len(dbars) > 2:
                o0, h0, l0, c0 = b0[1], b0[2], b0[3], b0[4]
                if c0 < o0:
                    gap = ((o0 - prev_dc) / prev_dc) if prev_dc > 0 else 0.0
                    rng0 = h0 - l0
                    cl_pos = ((c0 - l0) / rng0) if rng0 > 0 else 1.0
                    body_r = ((o0 - c0) / rng0) if rng0 > 0 else 0.0
                    daily_cands.setdefault(d, []).append((
                        orb_rvol, sym, is_fno, o0, h0, l0, c0, atr14_start,
                        prior_red, below_sma20, gap < 0.0, cl_pos <= 0.30, body_r >= 0.50, dbars[1:]
                    ))

            # S2: MTF 10D High Sweep deep-dive
            taken = set()
            for j, (t, o, h, l, c, v, vw) in enumerate(dbars):
                tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                vol20 = float(np.median(hist_v[-20:])) if len(hist_v) >= 10 else 0.0
                atr14 = float(np.mean(hist_tr[-14:])) if len(hist_tr) >= 5 else 0.0
                hist_v.append(v)
                hist_tr.append(tr)
                prev_c = c

                rng = h - l
                if rng <= 0 or vol20 <= 0 or atr14 <= 0 or t < "09:30" or t > "11:30":
                    continue
                vr = v / vol20
                if vr < req_vr:
                    continue
                hi_w = (h - max(o, c)) / rng
                if not (h > h10 and c < h10 and hi_w >= 0.70):
                    continue
                future = dbars[j + 1:]
                if not future:
                    continue
                sl = h + 0.5 * atr14
                rp = (sl - c) / c if c > 0 else 0.0
                if not (0.003 <= rp <= 0.030):
                    continue
                delta_neg = ((c - o) / rng) <= -0.15

                def _add2(sname: str, rmult: float):
                    if sname in taken:
                        return
                    tgt = (c - max(rmult * (sl - c), c * 0.010)) if rmult > 0 else 0.0
                    taken.add(sname)
                    res[sname][split_k].append(sim_short(future, c, sl, tgt))

                _add2("S2_Base_10D_W70_2R", 2.0)
                _add2("S2_10D_W70_2.5R", 2.5)
                _add2("S2_10D_W70_EOD", 0.0)
                if prior_red:
                    _add2("S2_10D_PriorDayRed_W70_2R", 2.0)
                if below_sma20:
                    _add2("S2_10D_Below_SMA20_W70_2R", 2.0)
                if is_fno:
                    _add2("S2_10D_FNO_Only_W70_2R", 2.0)
                if vr >= 2.5:
                    _add2("S2_10D_RVOL2.5_W70_2R", 2.0)
                if hi_w >= 0.75:
                    _add2("S2_10D_W75_2R", 2.0)
                if delta_neg:
                    _add2("S2_10D_DeltaNeg_W70_2R", 2.0)
                if t >= "09:45":
                    _add2("S2_10D_Skip0930_W70_2R", 2.0)
                if vw > 0 and c < vw:
                    _add2("S2_10D_CloseBelowVWAP_W70_2R", 2.0)

    # Evaluate S1 daily Top-5 / Top-3 cross-sectional RVOL SHORT variants
    for d, cands in daily_cands.items():
        cands.sort(key=lambda x: x[0], reverse=True)
        split_k = "OOS" if d >= split_date else "IS"
        for rank_i, row in enumerate(cands):
            (rv, sym, is_fno, o0, h0, l0, c0, atr14, prior_red, below_sma20, gap_dn, cl_bot30, body50, fut) = row
            if rank_i >= 5:
                break
            sl_15 = min(h0, c0 + 1.5 * atr14)
            if 0.003 <= (sl_15 - c0) / c0 <= 0.035:
                tr_base = sim_short(fut, c0, sl_15, 0.0)
                res["S1_Base_Top5_RVOL_SHORT_EOD"][split_k].append(tr_base)
                if rank_i < 3:
                    res["S1_Top3_RVOL_SHORT_EOD"][split_k].append(tr_base)
                if is_fno:
                    res["S1_FNO_Only_Top5_SHORT_EOD"][split_k].append(tr_base)
                if prior_red:
                    res["S1_PriorDayRed_Top5_SHORT_EOD"][split_k].append(tr_base)
                if below_sma20:
                    res["S1_Below_SMA20_Top5_SHORT_EOD"][split_k].append(tr_base)
                if gap_dn:
                    res["S1_GapDn_Only_Top5_SHORT_EOD"][split_k].append(tr_base)
                if cl_bot30:
                    res["S1_CloseBot30_Top5_SHORT_EOD"][split_k].append(tr_base)
                if body50:
                    res["S1_Body50_Top5_SHORT_EOD"][split_k].append(tr_base)
                res["S1_Target_3.0R_Top5_SHORT"][split_k].append(sim_short(fut, c0, sl_15, c0 - 3.0 * (sl_15 - c0)))
            sl_10 = min(h0, c0 + 1.0 * atr14)
            if 0.003 <= (sl_10 - c0) / c0 <= 0.035:
                res["S1_SL_1.0ATR_Top5_SHORT_EOD"][split_k].append(sim_short(fut, c0, sl_10, 0.0))
            sl_20 = min(h0, c0 + 2.0 * atr14)
            if 0.003 <= (sl_20 - c0) / c0 <= 0.035:
                res["S1_SL_2.0ATR_Top5_SHORT_EOD"][split_k].append(sim_short(fut, c0, sl_20, 0.0))

    payload = {"split_date": split_date, "sessions": len(sorted_dates), "friction_pct": 0.06, "S1": {}, "S2": {}}
    for title, group, key in [("STRATEGY 1: SSRN TOP-5 RVOL ORB15 SHORT (EOD)", s1_names, "S1"), ("STRATEGY 2: MTF 10D HIGH SWEEP (MORN W70 2R)", s2_names, "S2")]:
        print(f"\n=== {title} ===", flush=True)
        print(f"{'OK':>3} {'Variant':<31} {'IS N':>5} {'IS PF':>6} | {'OOS N':>5} {'WR%':>6} {'PF':>6} {'E(R)':>7} {'E(R) 95% CI':>15} {'AvgNet%':>8}", flush=True)
        rows_out = []
        for k in group:
            im, om = summarize(res[k]["IS"]), summarize(res[k]["OOS"])
            bp = im["pf"] > 1.0 and om["pf"] > 1.0
            rows_out.append((min(im["pf"], om["pf"]), bp, k, im, om))
        rows_out.sort(key=lambda x: x[0], reverse=True)
        for _, bp, k, im, om in rows_out:
            flag = "YES" if bp else "NO "
            rci = f"[{om['exp_r_ci95'][0]:+.3f},{om['exp_r_ci95'][1]:+.3f}]"
            print(f"{flag:>3} {k:<31} {im['n']:>5} {im['pf']:>6.2f} | {om['n']:>5} {om['wr']:>5.2f}% {om['pf']:>6.3f} {om['exp_r']:>+7.3f} {rci:>15} {om['avg_net_pct']:>+7.3f}%", flush=True)
            payload[key][k] = {"both_pos": bp, "IS": im, "OOS": om}

    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"\nSaved to {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
