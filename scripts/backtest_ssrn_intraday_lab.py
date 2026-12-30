"""SSRN & Journal-Backed Intraday / Scalping Strategy Lab across all 1,006 NSE stocks.

Tests low-parameter, published academic strategies strictly out-of-sample (60% IS / 40% OOS)
with 0.06% MIS round-trip friction:
1. Zarattini, Barbon & Aziz (SSRN 4729284): RVOL "Stocks-in-Play" 15m ORB (LONG/SHORT/BOTH, ATR stop, EOD 15:25)
2. Zarattini & Aziz (SSRN 4631351): VWAP Trend-Following (breakout above/below VWAP + hold until VWAP cross or 15:25)
3. Gao, Han, Li & Zhou (JFE 2018): Market Intraday Momentum (09:15-09:45 strong return -> 14:15-15:25 / 13:30-15:25)
4. Akbas et al. (JFE): Tug-of-War Overnight Gap Fade (Gap >= +2.0% / +3.0% failing below open/VWAP -> SHORT)
5. Lee (SSRN 6438039) & Bhatti (SSRN 6454659): VWAP Z-Score / Stretch Mean Reversion (fade >= 2.0-2.5% stretch back to VWAP)
6. Noise-Area Intraday Momentum (Zarattini et al. 2024): break outside +/- 1.0 * avg_15m_range from Open

R-multiple definition: R = Net PnL / Initial Cash Risk.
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
OUT_PATH = ROOT / "data" / "backtest_ssrn_intraday_lab.json"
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


def sim_fixed(future: List[Tuple[str, float, float, float, float, float, float]], side: str, ep: float, sl: float, tgt: float = 0.0) -> Tuple[float, float]:
    """If tgt <= 0, hold until SL or EOD (15:25 close)."""
    ex_px = future[-1][4]
    for _, _, fh, fl, _, _, _ in future:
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


def sim_vwap_exit(future: List[Tuple[str, float, float, float, float, float, float]], side: str, ep: float, sl: float) -> Tuple[float, float]:
    """Exit on SL, VWAP touch/cross, or EOD close."""
    ex_px = future[-1][4]
    for _, _, fh, fl, fc, _, vw in future:
        if side == "SHORT":
            if fh >= sl:
                ex_px = sl
                break
            if vw > 0 and fl <= vw:
                ex_px = max(vw, fl)
                break
        else:
            if fl <= sl:
                ex_px = sl
                break
            if vw > 0 and fh >= vw:
                ex_px = min(vw, fh)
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
        "1_ORB15_RVOL2_EOD_BOTH",
        "2_ORB15_RVOL2_EOD_LONG",
        "3_ORB15_RVOL2_EOD_SHORT",
        "4_ORB15_RVOL3_EOD_SHORT",
        "5_VWAP_Trend_RVOL2_EOD",
        "6_VWAP_Trend_FNO_SHORT",
        "7_GapUp_Fade_2pct_SHORT",
        "8_GapUp_Fade_3pct_SHORT",
        "9_GapDn_Bounce_2pct_LONG",
        "10_Gao_IntradayMom_1330_1525",
        "11_Gao_IntradayMom_1415_1525",
        "12_Gao_First30_SHORT_1415",
        "13_VWAP_Stretch_2.5pct_SHORT",
        "14_VWAP_Stretch_2.5pct_LONG",
        "15_NoiseArea_Break_15m_EOD",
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
        if len(days) < 15:
            continue
        s_days = sorted(days.keys())
        all_dates.update(s_days)
        sym_data.append((sym, sym in fno_set, s_days, days))

    sorted_dates = sorted(all_dates)
    split_date = sorted_dates[int(len(sorted_dates) * 0.6)]
    print(f"Loaded {len(sym_data)} symbols, {len(sorted_dates)} sessions (split={split_date}).", flush=True)

    for sym, is_fno, s_days, days in sym_data:
        orb_vols: List[float] = []
        day_ranges: List[float] = []
        hist_tr: List[float] = []
        prev_dc = 0.0
        prev_c = 0.0

        for i, d in enumerate(s_days):
            raw_bars = sorted(days[d], key=lambda x: x[0])
            # Attach running intraday VWAP to each bar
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
            dl = min(x[3] for x in dbars)
            do = b0[1]
            dc = dbars[-1][4]
            drng_pct = (dh - dl) / do if do > 0 else 0.0

            if i < 10:
                orb_vols.append(b0[5])
                day_ranges.append(drng_pct)
                for _, o, h, l, c, _, _ in dbars:
                    tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                    hist_tr.append(tr)
                    prev_c = c
                prev_dc = dc
                continue

            avg_orb_v = float(np.mean(orb_vols[-14:])) if orb_vols else 0.0
            avg_drng = float(np.mean(day_ranges[-14:])) if day_ranges else 0.015
            orb_rvol = (b0[5] / avg_orb_v) if avg_orb_v > 0 else 0.0
            atr14 = float(np.mean(hist_tr[-14:])) if hist_tr else 0.0

            orb_vols.append(b0[5])
            day_ranges.append(drng_pct)
            for _, o, h, l, c, _, _ in dbars:
                tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                hist_tr.append(tr)
                prev_c = c

            gap = ((do - prev_dc) / prev_dc) if prev_dc > 0 else 0.0
            prev_dc = dc
            if len(dbars) < 6 or atr14 <= 0 or b0[0] != "09:15":
                continue

            split_k = "OOS" if d >= split_date else "IS"
            orb_hi, orb_lo, orb_c, orb_o = b0[2], b0[3], b0[4], b0[1]

            # 1-4: Zarattini et al. (SSRN 4729284) — RVOL Stocks-in-Play 15m ORB, 1.0 ATR stop, EOD 15:25
            if orb_rvol >= 2.0:
                if orb_c > orb_o:
                    ep = orb_c
                    sl = max(orb_lo, ep - 1.5 * atr14)
                    if 0.003 <= (ep - sl) / ep <= 0.035:
                        tr_res = sim_fixed(dbars[1:], "LONG", ep, sl, 0.0)
                        res["1_ORB15_RVOL2_EOD_BOTH"][split_k].append(tr_res)
                        res["2_ORB15_RVOL2_EOD_LONG"][split_k].append(tr_res)
                elif orb_c < orb_o:
                    ep = orb_c
                    sl = min(orb_hi, ep + 1.5 * atr14)
                    if 0.003 <= (sl - ep) / ep <= 0.035:
                        tr_res = sim_fixed(dbars[1:], "SHORT", ep, sl, 0.0)
                        res["1_ORB15_RVOL2_EOD_BOTH"][split_k].append(tr_res)
                        res["3_ORB15_RVOL2_EOD_SHORT"][split_k].append(tr_res)
                        if orb_rvol >= 3.0:
                            res["4_ORB15_RVOL3_EOD_SHORT"][split_k].append(tr_res)

            # 5-6: Zarattini & Aziz (SSRN 4631351) — VWAP Trend (enter at 09:30/09:45 on break of VWAP with RVOL >= 2)
            if orb_rvol >= 2.0 and len(dbars) > 3:
                b1 = dbars[1]
                if b1[4] > b1[6] and b1[4] > b1[1]:
                    ep = b1[4]
                    sl = b1[6] * 0.996
                    if 0.003 <= (ep - sl) / ep <= 0.030:
                        res["5_VWAP_Trend_RVOL2_EOD"][split_k].append(sim_fixed(dbars[2:], "LONG", ep, sl, 0.0))
                elif b1[4] < b1[6] and b1[4] < b1[1]:
                    ep = b1[4]
                    sl = b1[6] * 1.004
                    if 0.003 <= (sl - ep) / ep <= 0.030:
                        tr_v = sim_fixed(dbars[2:], "SHORT", ep, sl, 0.0)
                        res["5_VWAP_Trend_RVOL2_EOD"][split_k].append(tr_v)
                        if is_fno:
                            res["6_VWAP_Trend_FNO_SHORT"][split_k].append(tr_v)

            # 7-9: Akbas et al. (JFE) — Overnight Gap Fade (enter on 09:15 bar closing against gap)
            if 0.020 <= gap <= 0.080 and orb_c < orb_o and orb_c < b0[6]:
                ep = orb_c
                sl = orb_hi + 0.3 * atr14
                if 0.003 <= (sl - ep) / ep <= 0.035:
                    tr_g = sim_fixed(dbars[1:], "SHORT", ep, sl, 0.0)
                    res["7_GapUp_Fade_2pct_SHORT"][split_k].append(tr_g)
                    if gap >= 0.030:
                        res["8_GapUp_Fade_3pct_SHORT"][split_k].append(tr_g)
            if -0.080 <= gap <= -0.020 and orb_c > orb_o and orb_c > b0[6]:
                ep = orb_c
                sl = orb_lo - 0.3 * atr14
                if 0.003 <= (ep - sl) / ep <= 0.035:
                    res["9_GapDn_Bounce_2pct_LONG"][split_k].append(sim_fixed(dbars[1:], "LONG", ep, sl, 0.0))

            # 10-12: Gao, Han, Li & Zhou (JFE 2018) — First 30m (09:15-09:45) -> Afternoon Continuation
            b30 = dbars[1]
            r30 = ((b30[4] - do) / do) if do > 0 else 0.0
            if abs(r30) >= 0.015:
                side_m = "LONG" if r30 > 0 else "SHORT"
                idx_1330 = next((idx for idx, x in enumerate(dbars) if x[0] == "13:30"), None)
                idx_1415 = next((idx for idx, x in enumerate(dbars) if x[0] == "14:15"), None)
                if idx_1330 and idx_1330 < len(dbars) - 1:
                    ep_m = dbars[idx_1330][4]
                    sl_m = ep_m * (0.985 if side_m == "LONG" else 1.015)
                    res["10_Gao_IntradayMom_1330_1525"][split_k].append(sim_fixed(dbars[idx_1330 + 1:], side_m, ep_m, sl_m, 0.0))
                if idx_1415 and idx_1415 < len(dbars) - 1:
                    ep_m = dbars[idx_1415][4]
                    sl_m = ep_m * (0.988 if side_m == "LONG" else 1.012)
                    tr_m = sim_fixed(dbars[idx_1415 + 1:], side_m, ep_m, sl_m, 0.0)
                    res["11_Gao_IntradayMom_1415_1525"][split_k].append(tr_m)
                    if side_m == "SHORT":
                        res["12_Gao_First30_SHORT_1415"][split_k].append(tr_m)

            # 13-14: Lee (SSRN 6438039) / Bhatti (SSRN 6454659) — VWAP Stretch >= 2.5% Mean Reversion
            taken_s = False
            taken_l = False
            for j in range(1, len(dbars) - 1):
                t, o, h, l, c, v, vw = dbars[j]
                if t > "14:30" or vw <= 0:
                    continue
                stretch = (c - vw) / vw
                if not taken_s and stretch >= 0.025 and c < o:
                    sl = h + 0.5 * atr14
                    if 0.003 <= (sl - c) / c <= 0.030:
                        taken_s = True
                        res["13_VWAP_Stretch_2.5pct_SHORT"][split_k].append(sim_vwap_exit(dbars[j + 1:], "SHORT", c, sl))
                if not taken_l and stretch <= -0.025 and c > o:
                    sl = l - 0.5 * atr14
                    if 0.003 <= (c - sl) / c <= 0.030:
                        taken_l = True
                        res["14_VWAP_Stretch_2.5pct_LONG"][split_k].append(sim_vwap_exit(dbars[j + 1:], "LONG", c, sl))

            # 15: Noise-Area Intraday Breakout (Open +/- 0.5 * avg_daily_range)
            upper_n = do * (1.0 + 0.5 * max(avg_drng, 0.012))
            lower_n = do * (1.0 - 0.5 * max(avg_drng, 0.012))
            for j in range(1, len(dbars) - 1):
                t, o, h, l, c, v, vw = dbars[j]
                if t > "13:30":
                    break
                if c > upper_n and c > vw:
                    sl = max(vw, c * 0.985)
                    res["15_NoiseArea_Break_15m_EOD"][split_k].append(sim_fixed(dbars[j + 1:], "LONG", c, sl, 0.0))
                    break
                elif c < lower_n and c < vw:
                    sl = min(vw, c * 1.015)
                    res["15_NoiseArea_Break_15m_EOD"][split_k].append(sim_fixed(dbars[j + 1:], "SHORT", c, sl, 0.0))
                    break

    ranked = []
    for k in names:
        im = summarize(res[k]["IS"])
        om = summarize(res[k]["OOS"])
        both_pos = im["pf"] > 1.0 and om["pf"] > 1.0
        # Rank heavily rewards BOTH IS & OOS profitability (worst-of-the-two floor)
        min_pf = min(im["pf"], om["pf"])
        score = (min_pf - 1.0) * 100.0 + om["exp_r"] * 50.0 + (20.0 if both_pos else 0.0)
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

    print("\n=== SSRN & ACADEMIC INTRADAY STRATEGIES RANKED (IS + OOS ROBUSTNESS) ===", flush=True)
    print(f"{'Rk':>2} {'OK':>3} {'Strategy':<29} {'IS N':>5} {'IS PF':>6} | {'OOS N':>5} {'WR%':>6} {'PF':>6} {'E(R)':>7} {'E(R) 95% CI':>15} {'AvgNet%':>8}", flush=True)
    for i, (sc, bp, k, im, om) in enumerate(ranked, 1):
        flag = "YES" if bp else "NO "
        rci = f"[{om['exp_r_ci95'][0]:+.3f},{om['exp_r_ci95'][1]:+.3f}]"
        print(f"{i:>2} {flag:>3} {k:<29} {im['n']:>5} {im['pf']:>6.2f} | {om['n']:>5} {om['wr']:>5.2f}% {om['pf']:>6.3f} {om['exp_r']:>+7.3f} {rci:>15} {om['avg_net_pct']:>+7.3f}%", flush=True)
    print(f"\nSaved to {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
