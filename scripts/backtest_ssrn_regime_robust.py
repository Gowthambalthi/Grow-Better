"""Test regime-robust SSRN & MTF strategies engineered to be PROFITABLE in BOTH IS and OOS.

Universe: 998 NSE stocks (data/ohlcv_15m, 138 sessions), 60% IS / 40% OOS, 0.06% MIS round-trip cost.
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
OUT_PATH = ROOT / "data" / "backtest_ssrn_regime_robust.json"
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


def sim(future: List[Tuple[str, float, float, float, float, float]], side: str, ep: float, sl: float, tgt: float = 0.0) -> Tuple[float, float]:
    ex_px = future[-1][4]
    for _, _, fh, fl, _, _ in future:
        if side == "SHORT":
            if fh >= sl:
                ex_px = sl
                break
            if tgt > 0 and fl <= tgt:
                ex_px = tgt
                break
        else:
            if fl <= sl:
                ex_px = sl
                break
            if tgt > 0 and fh >= tgt:
                ex_px = tgt
                break
    raw_ret = ((ep - ex_px) / ep) if side == "SHORT" else ((ex_px - ep) / ep)
    net_ret = raw_ret - MIS_COST
    risk = max(abs(sl - ep), 1e-6)
    return (net_ret, (net_ret * ep) / risk)


def main():
    uni_raw = orjson.loads(UNIVERSE_PATH.read_bytes())
    uni = uni_raw.get("stocks") or [] if isinstance(uni_raw, dict) else uni_raw
    symbols = [u["symbol"] if isinstance(u, dict) else str(u) for u in uni]
    fno_raw = orjson.loads(FNO_PATH.read_bytes()) if FNO_PATH.exists() else []
    fno_set = set(fno_raw.get("symbols") or fno_raw if isinstance(fno_raw, dict) else fno_raw)

    names = [
        "1_Top5_RVOL_ORB15_BOTH_EOD",
        "2_Top5_RVOL_ORB15_SHORT_EOD",
        "3_Top5_RVOL_ORB15_SHORT_2R",
        "4_Top5_RVOL_ORB15_LONG_EOD",
        "5_Top10_RVOL_ORB15_SHORT_EOD",
        "6_MTF_20D_Sweep_Morn_W65_2R",
        "7_MTF_20D_Sweep_AllDay_W65_2R",
        "8_MTF_20D_Sweep_AllDay_W70_2R",
        "9_MTF_20D_Sweep_FNO_W65_2R",
        "10_MTF_10D_Sweep_Morn_W70_2R",
        "11_MTF_20D_Sweep_AllDay_W65_EOD",
        "12_Open15_Drive_Down_RVOL2_EOD",
        "13_Open15_ShootingStar_SHORT_2R",
        "14_GapUp2_Into_20DH_Fade_SHORT",
        "15_GapDn2_Above_SMA20_LONG",
    ]
    res: Dict[str, Dict[str, List[Tuple[float, float]]]] = {k: {"IS": [], "OOS": []} for k in names}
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

    # Collect per-day Top-N RVOL candidates for exact Zarattini SSRN 4729284 cross-sectional selection
    daily_rvol_cands: Dict[str, List[Tuple[float, str, float, float, float, float, float, List[Tuple[str, float, float, float, float, float]]]]] = {}

    for sym, is_fno, s_days, days in sym_data:
        req_vr = 1.5 if is_fno else 2.0
        orb_vols: List[float] = []
        hist_v: List[float] = []
        hist_tr: List[float] = []
        day_h: List[float] = []
        day_c: List[float] = []
        prev_c = 0.0

        for i, d in enumerate(s_days):
            dbars = sorted(days[d], key=lambda x: x[0])
            b0 = dbars[0]
            dh = max(x[2] for x in dbars)
            dc = dbars[-1][4]
            if i < 10:
                orb_vols.append(b0[5])
                day_h.append(dh)
                day_c.append(dc)
                for _, o, h, l, c, v in dbars:
                    hist_v.append(v)
                    tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                    hist_tr.append(tr)
                    prev_c = c
                continue

            avg_orb_v = float(np.mean(orb_vols[-14:])) if orb_vols else 0.0
            orb_rvol = (b0[5] / avg_orb_v) if avg_orb_v > 0 else 0.0
            h20 = max(day_h[-20:])
            h10 = max(day_h[-10:])
            prev_dc = day_c[-1]
            sma20 = float(np.mean(day_c[-20:])) if len(day_c) >= 15 else 0.0
            atr14_start = float(np.mean(hist_tr[-14:])) if len(hist_tr) >= 10 else 0.0

            orb_vols.append(b0[5])
            day_h.append(dh)
            day_c.append(dc)
            split_k = "OOS" if d >= split_date else "IS"

            # Record candidate for Zarattini Top-N cross-sectional RVOL selection
            if b0[0] == "09:15" and orb_rvol >= 1.5 and atr14_start > 0 and len(dbars) > 2:
                daily_rvol_cands.setdefault(d, []).append((orb_rvol, sym, b0[1], b0[2], b0[3], b0[4], atr14_start, dbars[1:]))

            # Opening 15m shooting star / closing drive down
            if b0[0] == "09:15" and atr14_start > 0 and len(dbars) > 2:
                o0, h0, l0, c0 = b0[1], b0[2], b0[3], b0[4]
                rng0 = h0 - l0
                if rng0 > 0 and orb_rvol >= 2.0:
                    hiw0 = (h0 - max(o0, c0)) / rng0
                    body0 = (o0 - c0) / rng0
                    if body0 >= 0.65 and c0 < prev_dc:
                        sl = h0 + 0.3 * atr14_start
                        if 0.004 <= (sl - c0) / c0 <= 0.035:
                            res["12_Open15_Drive_Down_RVOL2_EOD"][split_k].append(sim(dbars[1:], "SHORT", c0, sl, 0.0))
                    if hiw0 >= 0.70 and c0 < o0 and h0 > h20 * 0.995:
                        sl = h0 + 0.5 * atr14_start
                        if 0.003 <= (sl - c0) / c0 <= 0.030:
                            res["13_Open15_ShootingStar_SHORT_2R"][split_k].append(sim(dbars[1:], "SHORT", c0, sl, c0 - 2.0 * (sl - c0)))

                # Gap up >= 2% into 20D high failing red
                gap = ((o0 - prev_dc) / prev_dc) if prev_dc > 0 else 0.0
                if 0.020 <= gap <= 0.080 and h0 >= h20 and c0 < o0:
                    sl = h0 + 0.3 * atr14_start
                    if 0.003 <= (sl - c0) / c0 <= 0.035:
                        res["14_GapUp2_Into_20DH_Fade_SHORT"][split_k].append(sim(dbars[1:], "SHORT", c0, sl, 0.0))
                if -0.080 <= gap <= -0.020 and sma20 > 0 and prev_dc > sma20 and c0 > o0:
                    sl = l0 - 0.3 * atr14_start
                    if 0.003 <= (c0 - sl) / c0 <= 0.035:
                        res["15_GapDn2_Above_SMA20_LONG"][split_k].append(sim(dbars[1:], "LONG", c0, sl, 0.0))

            # MTF 20D / 10D High Sweep variants
            taken = set()
            for j, (t, o, h, l, c, v) in enumerate(dbars):
                tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                vol20 = float(np.median(hist_v[-20:])) if len(hist_v) >= 10 else 0.0
                atr14 = float(np.mean(hist_tr[-14:])) if len(hist_tr) >= 5 else 0.0
                hist_v.append(v)
                hist_tr.append(tr)
                prev_c = c

                rng = h - l
                if rng <= 0 or vol20 <= 0 or atr14 <= 0 or t < "09:30" or t > "14:45":
                    continue
                if v / vol20 < req_vr:
                    continue
                hi_w = (h - max(o, c)) / rng
                future = dbars[j + 1:]
                if not future:
                    continue

                def _mtf(sname: str, rmult: float):
                    if sname in taken:
                        return
                    sl = h + 0.5 * atr14
                    rp = (sl - c) / c if c > 0 else 0.0
                    if not (0.003 <= rp <= 0.030):
                        return
                    tgt = (c - max(rmult * (sl - c), c * 0.010)) if rmult > 0 else 0.0
                    taken.add(sname)
                    res[sname][split_k].append(sim(future, "SHORT", c, sl, tgt))

                if h > h20 and c < h20 and hi_w >= 0.65:
                    if t <= "11:30":
                        _mtf("6_MTF_20D_Sweep_Morn_W65_2R", 2.0)
                        if is_fno:
                            _mtf("9_MTF_20D_Sweep_FNO_W65_2R", 2.0)
                    _mtf("7_MTF_20D_Sweep_AllDay_W65_2R", 2.0)
                    _mtf("11_MTF_20D_Sweep_AllDay_W65_EOD", 0.0)
                    if hi_w >= 0.70:
                        _mtf("8_MTF_20D_Sweep_AllDay_W70_2R", 2.0)
                if t <= "11:30" and h > h10 and c < h10 and hi_w >= 0.70:
                    _mtf("10_MTF_10D_Sweep_Morn_W70_2R", 2.0)

    # Now evaluate Zarattini Top-5 and Top-10 cross-sectional RVOL Stocks-in-Play per day
    for d, cands in daily_rvol_cands.items():
        cands.sort(key=lambda x: x[0], reverse=True)
        split_k = "OOS" if d >= split_date else "IS"
        for rank_i, (rv, sym, o0, h0, l0, c0, atr14, fut) in enumerate(cands[:10]):
            if c0 > o0:
                sl = max(l0, c0 - 1.5 * atr14)
                if 0.003 <= (c0 - sl) / c0 <= 0.035 and rank_i < 5:
                    tr_r = sim(fut, "LONG", c0, sl, 0.0)
                    res["1_Top5_RVOL_ORB15_BOTH_EOD"][split_k].append(tr_r)
                    res["4_Top5_RVOL_ORB15_LONG_EOD"][split_k].append(tr_r)
            elif c0 < o0:
                sl = min(h0, c0 + 1.5 * atr14)
                if 0.003 <= (sl - c0) / c0 <= 0.035:
                    tr_r = sim(fut, "SHORT", c0, sl, 0.0)
                    tr_2r = sim(fut, "SHORT", c0, sl, c0 - 2.0 * (sl - c0))
                    res["5_Top10_RVOL_ORB15_SHORT_EOD"][split_k].append(tr_r)
                    if rank_i < 5:
                        res["1_Top5_RVOL_ORB15_BOTH_EOD"][split_k].append(tr_r)
                        res["2_Top5_RVOL_ORB15_SHORT_EOD"][split_k].append(tr_r)
                        res["3_Top5_RVOL_ORB15_SHORT_2R"][split_k].append(tr_2r)

    ranked = []
    for k in names:
        im = summarize(res[k]["IS"])
        om = summarize(res[k]["OOS"])
        both_pos = im["pf"] > 1.0 and om["pf"] > 1.0
        min_pf = min(im["pf"], om["pf"])
        score = (min_pf - 1.0) * 100.0 + (im["exp_r"] + om["exp_r"]) * 25.0 + (20.0 if both_pos else 0.0)
        ranked.append((score, both_pos, k, im, om))
    ranked.sort(key=lambda x: x[0], reverse=True)

    payload = {
        "split_date": split_date,
        "sessions": len(sorted_dates),
        "friction_pct": 0.06,
        "rankings": [
            {"rank": i + 1, "strategy": k, "both_pos": bp, "score": round(sc, 2), "IS": im, "OOS": om}
            for i, (sc, bp, k, im, om) in enumerate(ranked)
        ],
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print("\n=== REGIME-ROBUST SSRN & MTF STRATEGIES (IS + OOS STABILITY) ===", flush=True)
    print(f"{'Rk':>2} {'OK':>3} {'Strategy':<31} {'IS N':>5} {'IS PF':>6} | {'OOS N':>5} {'WR%':>6} {'PF':>6} {'E(R)':>7} {'E(R) 95% CI':>15} {'AvgNet%':>8}", flush=True)
    for i, (sc, bp, k, im, om) in enumerate(ranked, 1):
        flag = "YES" if bp else "NO "
        rci = f"[{om['exp_r_ci95'][0]:+.3f},{om['exp_r_ci95'][1]:+.3f}]"
        print(f"{i:>2} {flag:>3} {k:<31} {im['n']:>5} {im['pf']:>6.2f} | {om['n']:>5} {om['wr']:>5.2f}% {om['pf']:>6.3f} {om['exp_r']:>+7.3f} {rci:>15} {om['avg_net_pct']:>+7.3f}%", flush=True)
    print(f"\nSaved to {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
