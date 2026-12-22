"""Backtest PDH Liquidity Sweep SHORT exit targets: Fixed R vs PDL vs min(PDL, R) vs PDL BE-trail.

Full 1,006-stock universe on data/ohlcv_15m/, IS vs OOS split, 0.06% MIS round-trip friction,
95% Wilson CI on Win Rate, and 95% CI on Expectancy E(R).
"""

import json
import math
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parent.parent
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
OHLCV_15M_DIR = ROOT / "data" / "ohlcv_15m"
OUT_PATH = ROOT / "data" / "backtest_sweep_target_pdl_vs_r.json"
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
        return {"n": 0, "wr": 0.0, "pf": 0.0, "exp_r": 0.0}
    wins = sum(1 for t in trades if t["net_ret"] > 0)
    gw = sum(t["net_ret"] for t in trades if t["net_ret"] > 0)
    gl = abs(sum(t["net_ret"] for t in trades if t["net_ret"] < 0))
    pf = round(gw / gl, 3) if gl > 0 else 99.0
    r_vals = [t["r_mult"] for t in trades]
    tgt_n = sum(1 for t in trades if t["exit_reason"] == "TARGET")
    sl_n = sum(1 for t in trades if t["exit_reason"] == "SL")
    eod_n = sum(1 for t in trades if t["exit_reason"] == "EOD")
    return {
        "n": n,
        "wr": round(wins / n * 100.0, 2),
        "wr_ci95": wilson_ci(wins, n),
        "pf": pf,
        "exp_r": round(float(np.mean(r_vals)), 3),
        "exp_r_ci95": exp_ci(r_vals),
        "avg_net_pct": round(float(np.mean([t["net_ret"] * 100.0 for t in trades])), 3),
        "tgt_pct": round(tgt_n / n * 100.0, 1),
        "sl_pct": round(sl_n / n * 100.0, 1),
        "eod_pct": round(eod_n / n * 100.0, 1),
    }


def main():
    uni_raw = orjson.loads(UNIVERSE_PATH.read_bytes())
    uni = uni_raw.get("stocks") or [] if isinstance(uni_raw, dict) else uni_raw
    symbols = [u["symbol"] if isinstance(u, dict) else str(u) for u in uni]
    files = [(s, OHLCV_15M_DIR / f"{s}.json") for s in symbols if (OHLCV_15M_DIR / f"{s}.json").exists()]
    print(f"Loaded {len(files)} 15m symbol files")

    variants = [
        "T1_Fixed_1.0R",
        "T2_Fixed_1.5R",
        "T3_Fixed_2.0R",
        "T4_PDL_Target",
        "T5_Nearest_PDL_or_1.5R",
        "T6_PDL_BE_Trail_2.0R",
    ]
    results = {v: {"IS": [], "OOS": []} for v in variants}

    all_dates = set()
    parsed_days_by_sym = []

    for sym, fp in files:
        try:
            raw = orjson.loads(fp.read_bytes())
            bars = raw.get("candles") or raw.get("data") or raw if isinstance(raw, list) else raw.get("candles", [])
            if not bars:
                continue
        except Exception:
            continue
        days: Dict[str, List[Dict[str, Any]]] = {}
        for b in bars:
            if isinstance(b, (list, tuple)) and len(b) >= 6:
                ts = str(b[0])
                bo, bh, bl, bc, bv = float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5] or 0.0)
            elif isinstance(b, dict):
                ts = str(b.get("date") or b.get("timestamp") or b.get("time") or "")
                bo, bh, bl, bc, bv = float(b["open"]), float(b["high"]), float(b["low"]), float(b["close"]), float(b.get("volume") or 0.0)
            else:
                continue
            if len(ts) < 16:
                continue
            d = ts[:10]
            hhmm = ts[11:16]
            if not ("09:15" <= hhmm <= "15:25"):
                continue
            days.setdefault(d, []).append({
                "t": hhmm, "o": bo, "h": bh, "l": bl, "c": bc, "v": bv,
            })
        if len(days) < 5:
            continue
        s_days = sorted(days.keys())
        all_dates.update(s_days)
        parsed_days_by_sym.append((sym, s_days, days))

    sorted_dates = sorted(all_dates)
    split_idx = int(len(sorted_dates) * 0.6)
    split_date = sorted_dates[split_idx]
    print(f"Total dates: {len(sorted_dates)} | IS < {split_date} <= OOS")

    for sym, s_days, days in parsed_days_by_sym:
        # rolling 20-bar volume & 14-bar ATR across concatenated bars
        hist_vols: List[float] = []
        hist_trs: List[float] = []
        prev_c = 0.0
        for i, d in enumerate(s_days):
            day_bars = sorted(days[d], key=lambda x: x["t"])
            if i == 0:
                for b in day_bars:
                    hist_vols.append(b["v"])
                    tr = (b["h"] - b["l"]) if prev_c <= 0 else max(b["h"] - b["l"], abs(b["h"] - prev_c), abs(b["l"] - prev_c))
                    hist_trs.append(tr)
                    prev_c = b["c"]
                continue

            prev_bars = sorted(days[s_days[i - 1]], key=lambda x: x["t"])
            pdh = max(b["h"] for b in prev_bars)
            pdl = min(b["l"] for b in prev_bars)
            split_key = "OOS" if d >= split_date else "IS"

            # Find first PDH sweep SHORT in 09:30-11:30 (V5/V6 style: wick >= 70%, RVOL >= 1.5x)
            triggered = False
            for j, b in enumerate(day_bars):
                o, h, l, c, v = b["o"], b["h"], b["l"], b["c"], b["v"]
                tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                vol20 = float(np.median(hist_vols[-20:])) if len(hist_vols) >= 10 else 0.0
                atr14 = float(np.mean(hist_trs[-14:])) if len(hist_trs) >= 5 else 0.0
                hist_vols.append(v)
                hist_trs.append(tr)
                prev_c = c

                if triggered:
                    continue
                if not ("09:30" <= b["t"] <= "11:30"):
                    continue
                rng = h - l
                if rng <= 0 or vol20 <= 0 or atr14 <= 0:
                    continue
                hi_w = (h - max(o, c)) / rng
                vr = v / vol20
                if not (h > pdh and c < pdh and c < o and hi_w >= 0.70 and vr >= 1.5):
                    continue
                ep = c
                sl = h + 0.5 * atr14
                risk = sl - ep
                rp = risk / ep if ep > 0 else 0.0
                if not (0.003 <= rp <= 0.025):
                    continue
                triggered = True

                future = [fb for fb in day_bars[j + 1:] if fb["t"] <= "15:15"]
                if not future:
                    continue

                for vname in variants:
                    if vname == "T1_Fixed_1.0R":
                        tgt = ep - 1.0 * risk
                    elif vname == "T2_Fixed_1.5R":
                        tgt = ep - 1.5 * risk
                    elif vname == "T3_Fixed_2.0R":
                        tgt = ep - 2.0 * risk
                    elif vname == "T4_PDL_Target":
                        if pdl >= ep:
                            continue
                        tgt = pdl
                    elif vname == "T5_Nearest_PDL_or_1.5R":
                        r15 = ep - 1.5 * risk
                        tgt = max(pdl, r15) if pdl < ep else r15
                    else:  # T6_PDL_BE_Trail_2.0R
                        tgt = ep - 2.0 * risk

                    cur_sl = sl
                    ex_px = future[-1]["c"]
                    ex_reason = "EOD"
                    for fb in future:
                        if fb["h"] >= cur_sl:
                            ex_px = cur_sl
                            ex_reason = "SL" if cur_sl == sl else "BE"
                            break
                        if fb["l"] <= tgt:
                            ex_px = tgt
                            ex_reason = "TARGET"
                            break
                        if vname == "T6_PDL_BE_Trail_2.0R" and pdl < ep and fb["l"] <= pdl:
                            cur_sl = ep

                    raw_ret = (ep - ex_px) / ep
                    net_ret = raw_ret - MIS_COST
                    r_mult = (net_ret * ep) / risk
                    results[vname][split_key].append({
                        "net_ret": net_ret,
                        "r_mult": r_mult,
                        "exit_reason": ex_reason,
                    })

    out = {"split_date": split_date, "total_dates": len(sorted_dates), "variants": {}}
    print("\n=== RESULTS (OOS Holdout) ===")
    print(f"{'Variant':<26} {'N':>5} {'WR%':>7} {'PF':>7} {'E(R)':>8} {'AvgNet%':>8} {'Tgt%':>6} {'SL%':>6}")
    for vname in variants:
        s_is = summarize(results[vname]["IS"])
        s_oos = summarize(results[vname]["OOS"])
        out["variants"][vname] = {"IS": s_is, "OOS": s_oos}
        print(f"{vname:<26} {s_oos['n']:>5} {s_oos['wr']:>6.2f}% {s_oos['pf']:>7.3f} {s_oos['exp_r']:>+8.3f} {s_oos['avg_net_pct']:>+7.3f}% {s_oos['tgt_pct']:>5.1f}% {s_oos['sl_pct']:>5.1f}%")

    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
