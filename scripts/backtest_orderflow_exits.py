"""Backtest Order-Flow (1m/5m Footprint Delta & Absorption) Exit Rules on 205 F&O stocks (data/ohlcv_1m_full).

Tests whether exiting on 1m/5m Delta flips or Absorption wicks when in profit (or anytime)
improves PF and Expectancy vs static 2.0R / +1.0R Break-Even.
"""

import json
import math
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parent.parent
FNO_PATH = ROOT / "data" / "fno_underlyings.json"
DIR_1M = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_orderflow_exits.json"
MIS_COST = 0.0006


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n == 0:
        return [0.0, 0.0]
    p = wins / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    m = (z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)) / d
    return [round(max(0.0, (c - m) * 100), 2), round(min(100.0, (c + m) * 100), 2)]


def exp_ci(r_vals: List[float], z: float = 1.96):
    n = len(r_vals)
    if n < 2:
        return [0.0, 0.0]
    arr = np.array(r_vals, dtype=float)
    mu = float(np.mean(arr))
    se = float(np.std(arr, ddof=1) / math.sqrt(n))
    return [round(mu - z * se, 3), round(mu + z * se, 3)]


def summarize(trades: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"n": 0, "wr": 0.0, "wr_ci95": [0.0, 0.0], "pf": 0.0, "exp_r": 0.0, "exp_r_ci95": [0.0, 0.0], "avg_net_pct": 0.0}
    wins = sum(1 for t in trades if t["net_ret"] > 0)
    gw = sum(t["net_ret"] for t in trades if t["net_ret"] > 0)
    gl = abs(sum(t["net_ret"] for t in trades if t["net_ret"] < 0))
    pf = round(gw / gl, 3) if gl > 0 else 99.0
    r_vals = [t["r_mult"] for t in trades]
    return {
        "n": n,
        "wr": round(wins / n * 100.0, 2),
        "wr_ci95": wilson_ci(wins, n),
        "pf": pf,
        "exp_r": round(float(np.mean(r_vals)), 3),
        "exp_r_ci95": exp_ci(r_vals),
        "avg_net_pct": round(float(np.mean([t["net_ret"] * 100.0 for t in trades])), 3),
    }


def bar_delta_pct(o: float, h: float, l: float, c: float) -> float:
    rng = h - l
    if rng <= 0:
        return 0.0
    return ((c - l) - (h - c)) / rng * 100.0


def main():
    fno_raw = orjson.loads(FNO_PATH.read_bytes())
    symbols = sorted([str(s).upper() for s in (fno_raw.get("symbols") or fno_raw)])
    rules = [
        "OF0_Static_2.0R",
        "OF0b_BE1R_2.0R",
        "OF1_1m_Flip70_InProfit",
        "OF2_2x1m_Pos50_InProfit",
        "OF3_5m_Flip40_InProfit",
        "OF4_5m_AbsorbWick_InProf",
        "OF5_5m_Flip50_Anytime",
    ]
    res = {r: {"IS": [], "OOS": []} for r in rules}
    all_dates = set()
    sym_data = []

    for sym in symbols:
        fp = DIR_1M / f"{sym}.json"
        if not fp.exists():
            continue
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles") or raw
        except Exception:
            continue
        days_1m: Dict[str, List[Dict[str, Any]]] = {}
        for b in candles:
            if not isinstance(b, (list, tuple)) or len(b) < 6:
                continue
            ts = str(b[0])
            if ts < "2026-03-27":
                continue
            d, hhmm = ts[:10], ts[11:16]
            if "09:15" <= hhmm <= "15:25":
                days_1m.setdefault(d, []).append({
                    "t": hhmm, "o": float(b[1]), "h": float(b[2]),
                    "l": float(b[3]), "c": float(b[4]), "v": float(b[5] or 0.0),
                })
        if len(days_1m) < 5:
            continue
        s_days = sorted(days_1m.keys())
        all_dates.update(s_days)
        sym_data.append((sym, s_days, days_1m))

    sorted_dates = sorted(all_dates)
    split_date = sorted_dates[int(len(sorted_dates) * 0.6)]
    print(f"Testing {len(sym_data)} F&O stocks | Split: {split_date}")

    for sym, s_days, days_1m in sym_data:
        hist_v15: List[float] = []
        hist_tr15: List[float] = []
        prev_c15 = 0.0
        day_highs: List[float] = []

        for i, d in enumerate(s_days):
            b1_all = sorted(days_1m[d], key=lambda x: x["t"])
            # Build 15m and 5m bars preserving 1m index slices
            b15_list = []
            b15_map: Dict[str, Dict[str, Any]] = {}
            for b1 in b1_all:
                hh, mm = int(b1["t"][:2]), int(b1["t"][3:5])
                k15 = f"{hh:02d}:{(mm // 15) * 15:02d}"
                cur = b15_map.get(k15)
                if cur is None:
                    cur = {"t": k15, "o": b1["o"], "h": b1["h"], "l": b1["l"], "c": b1["c"], "v": b1["v"]}
                    b15_map[k15] = cur
                    b15_list.append(cur)
                else:
                    cur["h"] = max(cur["h"], b1["h"])
                    cur["l"] = min(cur["l"], b1["l"])
                    cur["c"] = b1["c"]
                    cur["v"] += b1["v"]

            dh = max(b["h"] for b in b15_list)
            if i == 0:
                for b15 in b15_list:
                    hist_v15.append(b15["v"])
                    tr = (b15["h"] - b15["l"]) if prev_c15 <= 0 else max(b15["h"] - b15["l"], abs(b15["h"] - prev_c15), abs(b15["l"] - prev_c15))
                    hist_tr15.append(tr)
                    prev_c15 = b15["c"]
                day_highs.append(dh)
                continue

            pdh = day_highs[-1]
            day_highs.append(dh)
            split_k = "OOS" if d >= split_date else "IS"
            triggered = False

            for b15 in b15_list:
                o, h, l, c, v = b15["o"], b15["h"], b15["l"], b15["c"], b15["v"]
                tr = (h - l) if prev_c15 <= 0 else max(h - l, abs(h - prev_c15), abs(l - prev_c15))
                vol20 = float(np.median(hist_v15[-20:])) if len(hist_v15) >= 10 else 0.0
                atr14 = float(np.mean(hist_tr15[-14:])) if len(hist_tr15) >= 5 else 0.0
                hist_v15.append(v)
                hist_tr15.append(tr)
                prev_c15 = c

                if triggered or not ("09:30" <= b15["t"] <= "14:45"):
                    continue
                rng = h - l
                if rng <= 0 or vol20 <= 0 or atr14 <= 0:
                    continue
                hi_w = (h - max(o, c)) / rng
                if not (h > pdh and c < pdh and c < o and hi_w >= 0.70 and (v / vol20) >= 1.5):
                    continue
                ep = c
                sl = h + 0.5 * atr14
                risk = sl - ep
                if not (0.003 <= risk / ep <= 0.025):
                    continue
                triggered = True

                # Bar end time
                bh, bm = int(b15["t"][:2]), int(b15["t"][3:5])
                end_m = bh * 60 + bm + 15
                end_t = f"{end_m // 60:02d}:{end_m % 60:02d}"
                fut1 = [x for x in b1_all if end_t <= x["t"] <= "15:15"]
                if not fut1:
                    continue
                vol20_5 = vol20 / 3.0
                tgt = ep - 2.0 * risk

                for rname in rules:
                    cur_sl = sl
                    peak_r = 0.0
                    consec_pos1m = 0
                    # track 5m rolling bar
                    cur5_k = None
                    cur5 = None
                    ex_px = fut1[-1]["c"]

                    for x in fut1:
                        if x["h"] >= cur_sl:
                            ex_px = cur_sl
                            break
                        if x["l"] <= tgt:
                            ex_px = tgt
                            break
                        mfe_r = (ep - x["l"]) / risk
                        if mfe_r > peak_r:
                            peak_r = mfe_r
                        if rname == "OF0b_BE1R_2.0R" and peak_r >= 1.0:
                            cur_sl = min(cur_sl, ep)

                        d1 = bar_delta_pct(x["o"], x["h"], x["l"], x["c"])
                        cur_r = (ep - x["c"]) / risk

                        if rname == "OF1_1m_Flip70_InProfit" and cur_r >= 0.5 and d1 >= 70.0:
                            ex_px = x["c"]
                            break

                        if d1 >= 50.0:
                            consec_pos1m += 1
                        else:
                            consec_pos1m = 0
                        if rname == "OF2_2x1m_Pos50_InProfit" and cur_r >= 0.5 and consec_pos1m >= 2:
                            ex_px = x["c"]
                            break

                        # 5m bar aggregation
                        xh, xm = int(x["t"][:2]), int(x["t"][3:5])
                        k5 = f"{xh:02d}:{(xm // 5) * 5:02d}"
                        if cur5_k != k5:
                            if cur5 is not None:
                                d5 = bar_delta_pct(cur5["o"], cur5["h"], cur5["l"], cur5["c"])
                                r5 = cur5["h"] - cur5["l"]
                                lo_w5 = (min(cur5["o"], cur5["c"]) - cur5["l"]) / r5 if r5 > 0 else 0.0
                                vr5 = cur5["v"] / vol20_5 if vol20_5 > 0 else 0.0
                                if rname == "OF3_5m_Flip40_InProfit" and cur_r >= 0.5 and d5 >= 40.0 and vr5 >= 1.5:
                                    ex_px = cur5["c"]
                                    break
                                if rname == "OF4_5m_AbsorbWick_InProf" and cur_r >= 0.5 and lo_w5 >= 0.60 and d5 >= 30.0:
                                    ex_px = cur5["c"]
                                    break
                                if rname == "OF5_5m_Flip50_Anytime" and d5 >= 50.0 and vr5 >= 2.0:
                                    ex_px = cur5["c"]
                                    break
                            cur5_k = k5
                            cur5 = {"o": x["o"], "h": x["h"], "l": x["l"], "c": x["c"], "v": x["v"]}
                        else:
                            cur5["h"] = max(cur5["h"], x["h"])
                            cur5["l"] = min(cur5["l"], x["l"])
                            cur5["c"] = x["c"]
                            cur5["v"] += x["v"]

                    raw_ret = (ep - ex_px) / ep
                    net_ret = raw_ret - MIS_COST
                    r_mult = (net_ret * ep) / risk
                    res[rname][split_k].append({"net_ret": net_ret, "r_mult": r_mult})

    out = {"split_date": split_date, "rules": {}}
    print("\n=== ORDER-FLOW EXIT RULES BACKTEST (OOS HOLDOUT) ===")
    print(f"{'Rule':<26} {'IS PF':>6} | {'OOS N':>5} {'WR%':>7} {'WR 95% CI':>15} {'PF':>7} {'E(R)':>7} {'AvgNet%':>8}")
    for rname in rules:
        s_is = summarize(res[rname]["IS"])
        s_oos = summarize(res[rname]["OOS"])
        out["rules"][rname] = {"IS": s_is, "OOS": s_oos}
        ci_s = f"[{s_oos['wr_ci95'][0]:.1f},{s_oos['wr_ci95'][1]:.1f}]"
        print(f"{rname:<26} {s_is['pf']:>6.2f} | {s_oos['n']:>5} {s_oos['wr']:>6.2f}% {ci_s:>15} {s_oos['pf']:>7.3f} {s_oos['exp_r']:>+7.3f} {s_oos['avg_net_pct']:>+7.3f}%")

    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
