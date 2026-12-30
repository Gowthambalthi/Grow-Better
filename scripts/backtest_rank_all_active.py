"""Complete ranked backtest of all currently active live intraday strategies (1,006 NSE stocks).

Exact live rules:
- Strict sweeps: h > lvl, c < lvl, hi_w >= min_wick (no loose below-level doji fallback)
- ORB sweeps start at t >= 09:45 (skip 09:30-09:45 noise candle right after ORB forms)
- EOD exit at 15:25, MIS round-trip friction = 0.06%
- Chronological 60% IS / 40% OOS split, 95% Wilson WR CI & 95% E(R) CI
- R-multiple definition: R = Net PnL / Initial Cash Risk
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
PREV_BT_PATH = ROOT / "data" / "backtest_all_live_strategies.json"
OUT_PATH = ROOT / "data" / "backtest_rank_all_active.json"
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
        return {
            "n": 0, "wr": 0.0, "wr_ci95": [0.0, 0.0],
            "pf": 0.0, "exp_r": 0.0, "exp_r_ci95": [0.0, 0.0], "avg_net_pct": 0.0,
        }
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


def sim_exit(future: List[Tuple[str, float, float, float, float, float]], side: str, ep: float, sl: float, tgt: float) -> Tuple[float, float]:
    ex_px = future[-1][4]
    for _, _, fh, fl, _, _ in future:
        if side == "SHORT":
            if fh >= sl:
                ex_px = sl
                break
            if fl <= tgt:
                ex_px = tgt
                break
        else:
            if fl <= sl:
                ex_px = sl
                break
            if fh >= tgt:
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
        "Sweep_V1_20D_High_2.0R",
        "Sweep_V2_PDH_Red_2.0R",
        "Sweep_V3_DeltaFlip_2.0R",
        "S2_MTF_10D_BelowVWAP_2.0R",
        "Sweep_V5_Strict70_2.0R",
        "Sweep_V6_NF_Strict70_1.5R",
        "Sweep_V8_Conf_PDH_ORB_2.0R",
        "Sweep_V9_3D_High_2.0R",
        "Old_Fake_Breakout_V2",
        "FNO_GapDn_Bounce_LONG",
    ]
    res: Dict[str, Dict[str, List[Tuple[float, float]]]] = {k: {"IS": [], "OOS": []} for k in names}
    all_dates = set()
    sym_data = []

    print(f"Loading 15m data for {len(symbols)} symbols...", flush=True)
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
        if len(days) < 5:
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
            dbars = sorted(days[d], key=lambda x: x[0])
            dh = max(x[2] for x in dbars)
            dl = min(x[3] for x in dbars)
            do = dbars[0][1]
            dc = dbars[-1][4]
            if i == 0:
                for _, o, h, l, c, v in dbars:
                    hist_v.append(v)
                    tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                    hist_tr.append(tr)
                    prev_c = c
                day_h.append(dh)
                day_l.append(dl)
                day_o.append(do)
                day_c.append(dc)
                continue

            pdh = day_h[-1]
            pdl = day_l[-1]
            prior_red = day_c[-1] < day_o[-1]
            prev_dc = day_c[-1]
            h3_max = max(day_h[-3:])
            h10_max = max(day_h[-10:]) if len(day_h) >= 5 else h3_max
            h20_max = max(day_h[-20:]) if len(day_h) >= 10 else h3_max
            day_h.append(dh)
            day_l.append(dl)
            day_o.append(do)
            day_c.append(dc)

            orb_hi = dbars[0][2] if dbars[0][0] == "09:15" else 0.0
            pdh_fresh = pdh > 0 and (orb_hi <= 0 or orb_hi < pdh)
            split_k = "OOS" if d >= split_date else "IS"
            taken = set()

            # F&O Gap-Down Bounce (gap <= -1.5% on F&O, buy 09:30 if green confirmation, SL = day low, 1.5R)
            if is_fno and prev_dc > 0 and len(dbars) >= 3:
                gap_pct = (do - prev_dc) / prev_dc
                if -0.06 <= gap_pct <= -0.015:
                    b0 = dbars[0]
                    if b0[4] > b0[1]:  # first 15m bar closed green
                        ep_g = b0[4]
                        sl_g = b0[3] * 0.999
                        rp_g = (ep_g - sl_g) / ep_g if ep_g > 0 else 0.0
                        if 0.003 <= rp_g <= 0.030:
                            tgt_g = ep_g + 1.5 * (ep_g - sl_g)
                            res["FNO_GapDn_Bounce_LONG"][split_k].append(sim_exit(dbars[1:], "LONG", ep_g, sl_g, tgt_g))

            prev_bar_delta = 0.0
            cum_pv = cum_v = 0.0
            for j, (t, o, h, l, c, v) in enumerate(dbars):
                cum_pv += ((h + l + c) / 3.0) * v
                cum_v += v
                vw = (cum_pv / cum_v) if cum_v > 0 else c
                tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                vol20 = float(np.median(hist_v[-20:])) if len(hist_v) >= 10 else 0.0
                atr14 = float(np.mean(hist_tr[-14:])) if len(hist_tr) >= 5 else 0.0
                hist_v.append(v)
                hist_tr.append(tr)
                prev_c = c

                rng = h - l
                cur_delta = ((c - o) / rng * 100.0) if rng > 0 else 0.0
                p_delta = prev_bar_delta
                prev_bar_delta = cur_delta

                if rng <= 0 or vol20 <= 0 or atr14 <= 0 or t < "09:30" or t > "14:45":
                    continue
                vr = v / vol20
                hi_w = (h - max(o, c)) / rng
                lo_w = (min(o, c) - l) / rng
                future = dbars[j + 1:]
                if not future:
                    continue

                def _add(sname: str, side: str, rmult: float, min_tgt: float = 0.010):
                    if sname in taken:
                        return
                    ep = c
                    sl = (h + 0.5 * atr14) if side == "SHORT" else (l - 0.5 * atr14)
                    rp = abs(sl - ep) / ep if ep > 0 else 0.0
                    if not (0.003 <= rp <= 0.030):
                        return
                    dist = max(rmult * abs(sl - ep), ep * min_tgt)
                    tgt = (ep - dist) if side == "SHORT" else (ep + dist)
                    taken.add(sname)
                    res[sname][split_k].append(sim_exit(future, side, ep, sl, tgt))

                if vr >= req_vr:
                    # Sweep V1 (20D High Sweep, 09:30-11:30, 65%, 2.0R)
                    if t <= "11:30" and h20_max > 0 and h > h20_max and c < h20_max and hi_w >= 0.65:
                        _add("Sweep_V1_20D_High_2.0R", "SHORT", 2.0, 0.010)

                    # Sweep V2 (Prior-Day Red PDH Sweep, 2.0R)
                    if prior_red and pdh > 0 and h > pdh and c < pdh and hi_w >= 0.70:
                        _add("Sweep_V2_PDH_Red_2.0R", "SHORT", 2.0, 0.010)

                    # Sweep V3 (Delta-Flip PDH Sweep, 2.0R): prev 15m delta >= +20% -> current delta <= -15%
                    if pdh > 0 and h > pdh and c < pdh and hi_w >= 0.70 and p_delta >= 20.0 and cur_delta <= -15.0:
                        _add("Sweep_V3_DeltaFlip_2.0R", "SHORT", 2.0, 0.010)

                    # S2: MTF 10D High Sweep (09:30-11:30, Wick >= 70%, Close < VWAP, 2.0R)
                    if t <= "11:30" and h10_max > 0 and h > h10_max and c < h10_max and hi_w >= 0.70 and vw > 0 and c < vw:
                        _add("S2_MTF_10D_BelowVWAP_2.0R", "SHORT", 2.0, 0.010)

                    # V5 (strict 70%, PDH >= 09:30 or ORB >= 09:45, 2.0R)
                    orb_ok = t >= "09:45" and orb_hi > 0 and h > orb_hi and c < orb_hi
                    if hi_w >= 0.70 and ((pdh > 0 and h > pdh and c < pdh) or orb_ok):
                        _add("Sweep_V5_Strict70_2.0R", "SHORT", 2.0, 0.010)

                    # V6 (NF, strict 70%, fresh PDH >= 09:30 or ORB >= 09:45, 1.5R)
                    if hi_w >= 0.70 and ((pdh_fresh and h > pdh and c < pdh) or orb_ok):
                        _add("Sweep_V6_NF_Strict70_1.5R", "SHORT", 1.5, 0.008)

                    # V8 Confluence (t >= 09:45, PDH & ORB within 0.8%, strict 70%, 2.0R)
                    if t >= "09:45" and pdh > 0 and orb_hi > 0 and abs(pdh - orb_hi) / pdh <= 0.008:
                        z_lo = min(pdh, orb_hi)
                        if h > z_lo and c < z_lo and hi_w >= 0.70:
                            _add("Sweep_V8_Conf_PDH_ORB_2.0R", "SHORT", 2.0, 0.010)

                    # V9 (3D High, strict 70%, 2.0R)
                    if h3_max > 0 and h > h3_max and c < h3_max and hi_w >= 0.70:
                        _add("Sweep_V9_3D_High_2.0R", "SHORT", 2.0, 0.010)

                # Old Fake Breakout V2 (RVOL >= 2.5, tov >= 1Cr, wick >= 70%, 2.0R)
                if vr >= 2.5 and c * v >= 10_000_000:
                    if pdh > 0 and h > pdh and c < pdh and hi_w >= 0.70:
                        _add("Old_Fake_Breakout_V2", "SHORT", 2.0, 0.010)
                    elif pdl > 0 and l < pdl and c > pdl and lo_w >= 0.70:
                        _add("Old_Fake_Breakout_V2", "LONG", 2.0, 0.010)

    out: Dict[str, Any] = {}
    for k in names:
        out[k] = {"IS": summarize(res[k]["IS"]), "OOS": summarize(res[k]["OOS"])}

    # Include Gap_Go_Aligned from exact 1m full-universe run
    if PREV_BT_PATH.exists():
        prev = json.loads(PREV_BT_PATH.read_text(encoding="utf-8"))
        g = (prev.get("strategies") or {}).get("Gap_Go_Aligned")
        if g:
            out["Gap_Go_Aligned_1m"] = g

    # Composite rank score: prioritize OOS PF, OOS E(R), and positive IS PF bonus
    ranked = []
    for k, v in out.items():
        im, om = v["IS"], v["OOS"]
        score = (om["pf"] - 1.0) * 50.0 + om["exp_r"] * 80.0 + (im["pf"] - 1.0) * 15.0 + (om["wr"] - 45.0) * 0.5
        ranked.append((score, k, im, om))
    ranked.sort(key=lambda x: x[0], reverse=True)

    payload = {
        "split_date": split_date,
        "sessions": len(sorted_dates),
        "friction_pct": 0.06,
        "rankings": [
            {"rank": idx + 1, "strategy": k, "score": round(sc, 2), "IS": im, "OOS": om}
            for idx, (sc, k, im, om) in enumerate(ranked)
        ],
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print("\n=== ALL ACTIVE STRATEGIES RANKED (OUT-OF-SAMPLE HOLDOUT) ===", flush=True)
    print(f"{'Rk':>2} {'Strategy':<28} {'IS N':>5} {'IS PF':>6} | {'OOS N':>5} {'WR%':>6} {'WR 95% CI':>13} {'PF':>6} {'E(R)':>7} {'E(R) 95% CI':>15} {'AvgNet%':>8} {'Score':>6}", flush=True)
    for idx, (sc, k, im, om) in enumerate(ranked, 1):
        wci = f"[{om['wr_ci95'][0]:.1f},{om['wr_ci95'][1]:.1f}]"
        rci = f"[{om['exp_r_ci95'][0]:+.3f},{om['exp_r_ci95'][1]:+.3f}]"
        print(f"{idx:>2} {k:<28} {im['n']:>5} {im['pf']:>6.2f} | {om['n']:>5} {om['wr']:>5.2f}% {wci:>13} {om['pf']:>6.3f} {om['exp_r']:>+7.3f} {rci:>15} {om['avg_net_pct']:>+7.3f}% {sc:>6.2f}", flush=True)
    print(f"\nSaved to {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
