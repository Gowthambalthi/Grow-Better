"""SSRN-style institutional IS+OOS audit across ALL live sweep strategies (998 NSE stocks, 138 sessions).

Applies SSRN best practices:
- Strict chronological 60% In-Sample / 40% Out-of-Sample split
- Realistic 0.06% MIS round-trip friction + +1.0R auto break-even
- 95% Wilson Confidence Intervals on Win Rate
- 95% Confidence Intervals on Expectancy E(R) (R = Net PnL / Initial Cash Risk)
- Max Drawdown (1x equal-weight notional %)
- Dual-positive verdict: KEEP (IS PF > 1.0 & OOS PF > 1.0) vs WATCH (OOS > 1.0 only) vs DROP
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
OUT_PATH = ROOT / "data" / "backtest_ssrn_balanced_audit.json"
MIS_COST = 0.0006


def wilson_ci(wins: int, n: int, z: float = 1.96) -> List[float]:
    if n == 0:
        return [0.0, 0.0]
    p = wins / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    m = (z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)) / d
    return [round(max(0.0, (c - m) * 100), 1), round(min(100.0, (c + m) * 100), 1)]


def exp_ci(r_vals: List[float], z: float = 1.96) -> List[float]:
    n = len(r_vals)
    if n < 2:
        return [0.0, 0.0]
    arr = np.array(r_vals, dtype=float)
    mu = float(np.mean(arr))
    se = float(np.std(arr, ddof=1) / math.sqrt(n))
    return [round(mu - z * se, 3), round(mu + z * se, 3)]


def find_eq(vals: List[float], tol: float = 0.003, pick_max: bool = True) -> float:
    if len(vals) < 2:
        return 0.0
    last = vals[-1]
    best = 0.0
    for v in vals[:-1]:
        if v > 0 and last > 0 and abs(last - v) / max(last, v) <= tol:
            cand = max(last, v) if pick_max else min(last, v)
            if best == 0.0 or (cand > best if pick_max else cand < best):
                best = cand
    return best


def sim_be(future: List[Tuple[str, float, float, float, float, float, float]], side: str, ep: float, sl: float, tgt: float) -> Tuple[float, float]:
    risk = max(abs(sl - ep), 1e-6)
    be_trig = (ep - risk) if side == "SHORT" else (ep + risk)
    cur_sl = sl
    hit_be = False
    ex_px = future[-1][4]
    for _, _, fh, fl, _, _, _ in future:
        if side == "SHORT":
            if fh >= cur_sl:
                ex_px = cur_sl
                break
            if fl <= tgt:
                ex_px = tgt
                break
            if not hit_be and fl <= be_trig:
                hit_be = True
                cur_sl = ep
        else:
            if fl <= cur_sl:
                ex_px = cur_sl
                break
            if fh >= tgt:
                ex_px = tgt
                break
            if not hit_be and fh >= be_trig:
                hit_be = True
                cur_sl = ep
    raw = ((ep - ex_px) / ep) if side == "SHORT" else ((ex_px - ep) / ep)
    net = raw - MIS_COST
    return net, (net * ep) / risk


def summarize(trades: List[Tuple[float, float]]) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"n": 0, "wr": 0.0, "wr_ci": [0.0, 0.0], "pf": 0.0, "exp_r": 0.0, "r_ci": [0.0, 0.0], "avg_net": 0.0, "dd": 0.0}
    rets = [t[0] for t in trades]
    rvals = [t[1] for t in trades]
    wins = sum(1 for r in rets if r > 0)
    gw = sum(r for r in rets if r > 0)
    gl = abs(sum(r for r in rets if r < 0))
    eq = pk = dd = 0.0
    for r in rets:
        eq += r * 100.0
        if eq > pk:
            pk = eq
        if pk - eq > dd:
            dd = pk - eq
    return {
        "n": n,
        "wr": round(wins / n * 100.0, 1),
        "wr_ci": wilson_ci(wins, n),
        "pf": round(gw / gl, 3) if gl > 0 else 99.0,
        "exp_r": round(float(np.mean(rvals)), 3),
        "r_ci": exp_ci(rvals),
        "avg_net": round(float(np.mean([r * 100.0 for r in rets])), 3),
        "dd": round(dd, 1),
    }


def main():
    uni_raw = orjson.loads(UNIVERSE_PATH.read_bytes())
    uni = uni_raw.get("stocks") or [] if isinstance(uni_raw, dict) else uni_raw
    symbols = [u["symbol"] if isinstance(u, dict) else str(u) for u in uni]
    fno_raw = orjson.loads(FNO_PATH.read_bytes()) if FNO_PATH.exists() else []
    fno_set = set(fno_raw.get("symbols") or fno_raw if isinstance(fno_raw, dict) else fno_raw)

    names = [
        "EQL_30D_LONG_DeltaFlip",
        "EQL_60D_LONG_DeltaFlip",
        "EQL_60D_LONG_Pierce025",
        "EQL_30D_LONG_d5ge10",
        "S2_10D_VWAP_Pierce025",
        "V1_20D_SL10_Pierce025",
        "V3_20D_DeltaFlip_P025",
        "V3_PDH_DeltaFlip_P025",
        "EQH_2D_SL075_P025",
        "V2b_PDH_Red_P025",
        "V5_PDH_P015",
        "V9_3D_P025",
    ]
    res: Dict[str, Dict[str, List[Tuple[float, float]]]] = {k: {"IS": [], "OOS": []} for k in names}
    all_dates = set()
    sym_data = []

    for sym in symbols:
        fp = DIR_15M / f"{sym}.json"
        if not fp.exists():
            continue
        try:
            candles = orjson.loads(fp.read_bytes()).get("candles") or []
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
    print(f"Loaded {len(sym_data)} symbols, {len(sorted_dates)} sessions (split={split_date}).", flush=True)

    for sym, is_fno, s_days, days in sym_data:
        req_vr = 1.5 if is_fno else 2.0
        hist_v: List[float] = []
        hist_tr: List[float] = []
        day_h: List[float] = []
        day_l: List[float] = []
        day_o: List[float] = []
        day_c: List[float] = []
        prev_c = 0.0

        for i, d in enumerate(s_days):
            raw_bars = sorted(days[d], key=lambda x: x[0])
            cum_pv = cum_v = 0.0
            dbars: List[Tuple[str, float, float, float, float, float, float]] = []
            for t, o, h, l, c, v in raw_bars:
                cum_pv += ((h + l + c) / 3.0) * v
                cum_v += v
                dbars.append((t, o, h, l, c, v, (cum_pv / cum_v) if cum_v > 0 else c))
            dh = max(x[2] for x in dbars)
            dl = min(x[3] for x in dbars)
            do = dbars[0][1]
            dc = dbars[-1][4]
            if i < 10:
                for _, o, h, l, c, v, _ in dbars:
                    hist_v.append(v)
                    tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                    hist_tr.append(tr)
                    prev_c = c
                day_h.append(dh); day_l.append(dl); day_o.append(do); day_c.append(dc)
                continue

            pdh = day_h[-1]
            prior_red = day_c[-1] < day_o[-1]
            h3 = max(day_h[-3:])
            h10 = max(day_h[-10:]) if len(day_h) >= 5 else h3
            h20 = max(day_h[-20:]) if len(day_h) >= 10 else h3
            eqh2 = find_eq(day_h[-2:], 0.003, True)
            eql30 = find_eq(day_l[-30:], 0.003, False) if len(day_l) >= 10 else 0.0
            eql60 = find_eq(day_l[-60:], 0.003, False) if len(day_l) >= 20 else 0.0
            day_h.append(dh); day_l.append(dl); day_o.append(do); day_c.append(dc)

            orb_hi = dbars[0][2] if dbars[0][0] == "09:15" else 0.0
            orb_lo = dbars[0][3] if dbars[0][0] == "09:15" else 0.0
            split_k = "OOS" if d >= split_date else "IS"
            taken = set()
            prev_d = 0.0

            for j, (t, o, h, l, c, v, vw) in enumerate(dbars):
                tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                vol20 = float(np.median(hist_v[-20:])) if len(hist_v) >= 10 else 0.0
                atr = float(np.mean(hist_tr[-14:])) if len(hist_tr) >= 5 else 0.0
                hist_v.append(v); hist_tr.append(tr); prev_c = c

                rng = h - l
                cur_d = ((c - o) / rng * 100.0) if rng > 0 else 0.0
                pd_bar = prev_d
                prev_d = cur_d
                if rng <= 0 or vol20 <= 0 or atr <= 0 or t < "09:30" or t > "14:45":
                    continue
                if v / vol20 < req_vr:
                    continue
                hi_w = (h - max(o, c)) / rng
                lo_w = (min(o, c) - l) / rng
                future = dbars[j + 1:]
                if not future:
                    continue

                def _add(sname: str, side: str, sl_m: float):
                    if sname in taken:
                        return
                    sl = (h + sl_m * atr) if side == "SHORT" else (l - sl_m * atr)
                    rp = abs(sl - c) / c if c > 0 else 0.0
                    if not (0.003 <= rp <= 0.035):
                        return
                    dist = max(2.0 * abs(sl - c), c * 0.010)
                    tgt = (c - dist) if side == "SHORT" else (c + dist)
                    taken.add(sname)
                    res[sname][split_k].append(sim_be(future, side, c, sl, tgt))

                # SHORT sweeps
                if hi_w >= 0.70:
                    if pdh > 0 and h > pdh and c < pdh:
                        if (h - pdh) >= 0.15 * atr:
                            _add("V5_PDH_P015", "SHORT", 0.5)
                        if (h - pdh) >= 0.25 * atr:
                            if prior_red:
                                _add("V2b_PDH_Red_P025", "SHORT", 0.5)
                            if pd_bar >= 20.0 and cur_d <= -15.0:
                                _add("V3_PDH_DeltaFlip_P025", "SHORT", 0.5)
                    if h3 > 0 and h > h3 and c < h3 and (h - h3) >= 0.25 * atr:
                        _add("V9_3D_P025", "SHORT", 0.5)
                    if t <= "11:30":
                        if h10 > 0 and h > h10 and c < h10 and vw > 0 and c < vw and (h - h10) >= 0.25 * atr:
                            _add("S2_10D_VWAP_Pierce025", "SHORT", 0.5)
                        if h20 > 0 and (orb_hi <= 0 or orb_hi < h20) and h > h20 and c < h20 and (h - h20) >= 0.25 * atr:
                            _add("V1_20D_SL10_Pierce025", "SHORT", 1.0)
                            if pd_bar >= 20.0 and cur_d <= -15.0:
                                _add("V3_20D_DeltaFlip_P025", "SHORT", 0.5)
                        if eqh2 > 0 and (orb_hi <= 0 or orb_hi < eqh2) and h > eqh2 and c < eqh2 and (h - eqh2) >= 0.25 * atr:
                            _add("EQH_2D_SL075_P025", "SHORT", 0.75)

                # LONG EQL sweeps
                if t <= "11:30" and lo_w >= 0.70:
                    if eql30 > 0 and (orb_lo <= 0 or orb_lo > eql30) and l < eql30 and c > eql30:
                        if cur_d >= 10.0:
                            _add("EQL_30D_LONG_d5ge10", "LONG", 0.5)
                        if pd_bar <= -20.0 and cur_d >= 15.0:
                            _add("EQL_30D_LONG_DeltaFlip", "LONG", 0.5)
                    if eql60 > 0 and (orb_lo <= 0 or orb_lo > eql60) and l < eql60 and c > eql60:
                        if cur_d >= 10.0 and (eql60 - l) >= 0.25 * atr:
                            _add("EQL_60D_LONG_Pierce025", "LONG", 0.5)
                        if pd_bar <= -20.0 and cur_d >= 15.0:
                            _add("EQL_60D_LONG_DeltaFlip", "LONG", 0.5)

    ranked = []
    for k in names:
        im = summarize(res[k]["IS"])
        om = summarize(res[k]["OOS"])
        if im["pf"] > 1.0 and om["pf"] > 1.0:
            verdict = "KEEP (IS+OOS+)"
        elif om["pf"] > 1.0:
            verdict = "WATCH (OOS+)"
        else:
            verdict = "DROP"
        score = (min(im["pf"], om["pf"]) - 1.0) * 60.0 + om["exp_r"] * 80.0 + (im["pf"] - 1.0) * 15.0
        ranked.append((score, verdict, k, im, om))
    ranked.sort(key=lambda x: x[0], reverse=True)

    print("\n=== SSRN-STYLE INSTITUTIONAL AUDIT (998 NSE, 138 Sessions, 0.06% MIS, +1.0R BE) ===")
    print(f"{'Rk':>2} {'Strategy':<24} {'IS N':>4} {'IS PF':>5} | {'OOS N':>5} {'WR%':>5} {'WR 95% CI':>12} {'OOS PF':>6} {'E(R)':>6} {'E(R) 95% CI':>14} {'DD%':>5} {'Verdict'}")
    out_rows = []
    for idx, (sc, vd, k, im, om) in enumerate(ranked, 1):
        wci = f"[{om['wr_ci'][0]:.1f},{om['wr_ci'][1]:.1f}]"
        rci = f"[{om['r_ci'][0]:+.2f},{om['r_ci'][1]:+.2f}]"
        print(f"{idx:>2} {k:<24} {im['n']:>4} {im['pf']:>5.2f} | {om['n']:>5} {om['wr']:>4.1f}% {wci:>12} {om['pf']:>6.3f} {om['exp_r']:>+6.3f} {rci:>14} {om['dd']:>4.1f}% {vd}")
        out_rows.append({"rank": idx, "strategy": k, "verdict": vd, "score": round(sc, 2), "IS": im, "OOS": om})

    OUT_PATH.write_text(json.dumps({"split_date": split_date, "sessions": len(sorted_dates), "rankings": out_rows}, indent=2), encoding="utf-8")
    print(f"\nSaved to {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
