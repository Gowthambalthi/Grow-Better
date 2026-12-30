"""Backtest Exit & Trailing-Stop rules on 15m Liquidity Sweeps across 998 stocks (IS vs OOS, 0.06% MIS friction)."""

import json
import math
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parent.parent
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
DIR_15M = ROOT / "data" / "ohlcv_15m"
OUT_PATH = ROOT / "data" / "backtest_exit_trailing_rules.json"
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


def main():
    uni_raw = orjson.loads(UNIVERSE_PATH.read_bytes())
    uni = uni_raw.get("stocks") or [] if isinstance(uni_raw, dict) else uni_raw
    symbols = [u["symbol"] if isinstance(u, dict) else str(u) for u in uni]

    rules = [
        "E0_Static_2.0R",
        "E1_BE_at_0.5R",
        "E2_BE_at_0.75R",
        "E3_BE_at_1.0R",
        "E4_Step_Trail_2.0R",
        "E5_HalfPeak_Trail",
        "E6_Static_1.5R",
        "E7_BE0.75_Target1.5R",
    ]
    res = {r: {"IS": [], "OOS": []} for r in rules}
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
        days: Dict[str, List[Dict[str, Any]]] = {}
        for b in candles:
            if not isinstance(b, (list, tuple)) or len(b) < 6:
                continue
            ts = str(b[0])
            if len(ts) < 16:
                continue
            d, hhmm = ts[:10], ts[11:16]
            if "09:15" <= hhmm <= "15:25":
                days.setdefault(d, []).append({
                    "t": hhmm, "o": float(b[1]), "h": float(b[2]),
                    "l": float(b[3]), "c": float(b[4]), "v": float(b[5] or 0.0),
                })
        if len(days) < 5:
            continue
        s_days = sorted(days.keys())
        all_dates.update(s_days)
        sym_data.append((sym, s_days, days))

    sorted_dates = sorted(all_dates)
    split_date = sorted_dates[int(len(sorted_dates) * 0.6)]

    for sym, s_days, days in sym_data:
        hist_vols: List[float] = []
        hist_trs: List[float] = []
        prev_c = 0.0
        for i, d in enumerate(s_days):
            dbars = sorted(days[d], key=lambda x: x["t"])
            if i == 0:
                for b in dbars:
                    hist_vols.append(b["v"])
                    tr = (b["h"] - b["l"]) if prev_c <= 0 else max(b["h"] - b["l"], abs(b["h"] - prev_c), abs(b["l"] - prev_c))
                    hist_trs.append(tr)
                    prev_c = b["c"]
                continue

            prev_bars = sorted(days[s_days[i - 1]], key=lambda x: x["t"])
            pdh = max(b["h"] for b in prev_bars)
            split_k = "OOS" if d >= split_date else "IS"
            triggered = False

            for j, b in enumerate(dbars):
                o, h, l, c, v = b["o"], b["h"], b["l"], b["c"], b["v"]
                tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                vol20 = float(np.median(hist_vols[-20:])) if len(hist_vols) >= 10 else 0.0
                atr14 = float(np.mean(hist_trs[-14:])) if len(hist_trs) >= 5 else 0.0
                hist_vols.append(v)
                hist_trs.append(tr)
                prev_c = c

                if triggered or not ("09:30" <= b["t"] <= "14:45"):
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
                future = [fb for fb in dbars[j + 1:] if fb["t"] <= "15:15"]
                if not future:
                    continue

                for rname in rules:
                    cur_sl = sl
                    peak_r = 0.0
                    tgt_r = 1.5 if ("1.5R" in rname) else 2.0
                    tgt_px = ep - tgt_r * risk
                    ex_px = future[-1]["c"]
                    for fb in future:
                        if fb["h"] >= cur_sl:
                            ex_px = cur_sl
                            break
                        if fb["l"] <= tgt_px:
                            ex_px = tgt_px
                            break
                        bar_mfe_r = (ep - fb["l"]) / risk
                        if bar_mfe_r > peak_r:
                            peak_r = bar_mfe_r
                        if rname == "E1_BE_at_0.5R" and peak_r >= 0.5:
                            cur_sl = min(cur_sl, ep)
                        elif rname in ("E2_BE_at_0.75R", "E7_BE0.75_Target1.5R") and peak_r >= 0.75:
                            cur_sl = min(cur_sl, ep)
                        elif rname == "E3_BE_at_1.0R" and peak_r >= 1.0:
                            cur_sl = min(cur_sl, ep)
                        elif rname == "E4_Step_Trail_2.0R":
                            if peak_r >= 1.5:
                                cur_sl = min(cur_sl, ep - 1.0 * risk)
                            elif peak_r >= 1.0:
                                cur_sl = min(cur_sl, ep - 0.5 * risk)
                            elif peak_r >= 0.75:
                                cur_sl = min(cur_sl, ep)
                        elif rname == "E5_HalfPeak_Trail" and peak_r >= 0.6:
                            cur_sl = min(cur_sl, ep - 0.5 * peak_r * risk)

                    raw_ret = (ep - ex_px) / ep
                    net_ret = raw_ret - MIS_COST
                    r_mult = (net_ret * ep) / risk
                    res[rname][split_k].append({"net_ret": net_ret, "r_mult": r_mult})

    out = {"split_date": split_date, "rules": {}}
    print("\n=== EXIT / TRAILING RULES BACKTEST (OOS HOLDOUT) ===")
    print(f"{'Rule':<24} {'IS PF':>6} | {'OOS N':>6} {'WR%':>7} {'WR 95% CI':>15} {'PF':>7} {'E(R)':>7} {'AvgNet%':>8}")
    for rname in rules:
        s_is = summarize(res[rname]["IS"])
        s_oos = summarize(res[rname]["OOS"])
        out["rules"][rname] = {"IS": s_is, "OOS": s_oos}
        ci_s = f"[{s_oos['wr_ci95'][0]:.1f},{s_oos['wr_ci95'][1]:.1f}]"
        print(f"{rname:<24} {s_is['pf']:>6.2f} | {s_oos['n']:>6} {s_oos['wr']:>6.2f}% {ci_s:>15} {s_oos['pf']:>7.3f} {s_oos['exp_r']:>+7.3f} {s_oos['avg_net_pct']:>+7.3f}%")

    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
