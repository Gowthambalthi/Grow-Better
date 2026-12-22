"""
Backtest: FluxCharts Liquidity Sweep (No Wick Requirement -> Multi-Bar Sweep & Reclaim / FVG + 1:2 RR)
Universe: Full 1,006 liquid NSE stocks (data/universe_filtered.json)
Corpus:   data/ohlcv_15m/*.json
Splits:   First 55% sessions = In-Sample | Last 45% sessions = Out-of-Sample
"""
import glob
import json
import math
import os
import statistics
from collections import defaultdict
from typing import Any, Dict, List, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OHLCV_DIR = os.path.join(BASE_DIR, "data", "ohlcv_15m")
UNIVERSE_PATH = os.path.join(BASE_DIR, "data", "universe_filtered.json")
OUT_PATH = os.path.join(BASE_DIR, "data", "backtest_flux_liquidity_sweep_1006.json")

MIS_COST = 0.0007
AVG_VOL20_MIN = 500_000
AVG_TOV_CR_MIN = 25.0


def wilson_ci(wins: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return (round(max(0.0, (center - half) * 100.0), 2), round(min(100.0, (center + half) * 100.0), 2))


def mean_ci(vals: List[float], z: float = 1.96) -> Tuple[float, float, float]:
    n = len(vals)
    if n == 0:
        return (0.0, 0.0, 0.0)
    m = sum(vals) / n
    if n < 2:
        return (round(m, 4), round(m, 4), round(m, 4))
    se = statistics.stdev(vals) / math.sqrt(n)
    return (round(m, 4), round(m - z * se, 4), round(m + z * se, 4))


def summarize(trades: List[Dict[str, Any]], total_days: int) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"trades": 0, "calls_pw": 0.0, "wr": 0.0, "wr_ci": [0.0, 0.0], "pf": 0.0, "exp_r": 0.0, "exp_ci": [0.0, 0.0], "net_r": 0.0, "dd_r": 0.0}
    rs = [t["r_mult"] for t in trades]
    wins = sum(1 for r in rs if r > 0)
    gw = sum(r for r in rs if r > 0)
    gl = abs(sum(r for r in rs if r < 0))
    pf = round((gw / gl) if gl > 0 else (99.0 if gw > 0 else 0.0), 2)
    m, lo, hi = mean_ci(rs)
    eq, peak, dd = 0.0, 0.0, 0.0
    for r in rs:
        eq += r
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    return {
        "trades": n,
        "calls_pw": round(n / max(total_days / 5.0, 1.0), 2),
        "wr": round(wins / n * 100.0, 2),
        "wr_ci": list(wilson_ci(wins, n)),
        "pf": pf,
        "exp_r": m,
        "exp_ci": [lo, hi],
        "net_r": round(sum(rs), 2),
        "dd_r": round(dd, 2),
        "tgt": sum(1 for t in trades if t["outcome"] == "TGT"),
        "sl": sum(1 for t in trades if t["outcome"] == "SL"),
        "eod": sum(1 for t in trades if t["outcome"] == "EOD"),
    }


def sim_trade(bars: List[Dict[str, Any]], start_idx: int, side: str, ep: float, sl: float, tgt: float) -> Tuple[str, float]:
    risk = abs(ep - sl)
    if risk <= 0 or ep <= 0:
        return ("SKIP", 0.0)
    outcome, exit_px = "EOD", ep
    for j in range(start_idx, len(bars)):
        b = bars[j]
        if b["t"] >= "15:00":
            exit_px = b["c"]
            outcome = "EOD"
            break
        bh, bl = b["h"], b["l"]
        if side == "SHORT":
            if bh >= sl:
                exit_px, outcome = sl, "SL"
                break
            if bl <= tgt:
                exit_px, outcome = tgt, "TGT"
                break
        else:
            if bl <= sl:
                exit_px, outcome = sl, "SL"
                break
            if bh >= tgt:
                exit_px, outcome = tgt, "TGT"
                break
        exit_px = b["c"]
    raw_pnl = ((ep - exit_px) / ep) if side == "SHORT" else ((exit_px - ep) / ep)
    net_pnl = raw_pnl - MIS_COST
    risk_pct = risk / ep
    return (outcome, round(net_pnl / risk_pct, 4))


def cap_top2_per_bar(trades: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_bar = defaultdict(list)
    for t in trades:
        by_bar[(t["d"], t["t"])].append(t)
    kept = []
    for k in sorted(by_bar.keys()):
        grp = sorted(by_bar[k], key=lambda x: x["score"], reverse=True)[:2]
        kept.extend(grp)
    return kept


def main():
    with open(UNIVERSE_PATH, "r", encoding="utf-8") as f:
        u_raw = json.load(f)
    u_syms = {x["symbol"] if isinstance(x, dict) else x for x in (u_raw.get("stocks", u_raw) if isinstance(u_raw, dict) else u_raw)}
    files = sorted(glob.glob(os.path.join(OHLCV_DIR, "*.json")))

    all_dates = set()
    stock_days = []
    for fp in files:
        sym = os.path.basename(fp).replace(".json", "")
        if sym not in u_syms:
            continue
        try:
            with open(fp, "r", encoding="utf-8") as f:
                raw = json.load(f)
            candles = raw.get("candles", raw) if isinstance(raw, dict) else raw
        except Exception:
            continue
        if not candles or len(candles) < 100:
            continue

        by_day = defaultdict(list)
        for c in candles:
            if isinstance(c, (list, tuple)) and len(c) >= 6:
                ts = str(c[0])
                d, t = ts[:10], ts[11:16]
                if not d or not t or t < "09:15" or t > "15:15":
                    continue
                by_day[d].append({
                    "t": t, "o": float(c[1]), "h": float(c[2]),
                    "l": float(c[3]), "c": float(c[4]), "v": float(c[5]),
                })
            elif isinstance(c, dict):
                ts = str(c.get("ts") or c.get("date") or "")
                d, t = ts[:10], ts[11:16]
                if not d or not t or t < "09:15" or t > "15:15":
                    continue
                by_day[d].append({
                    "t": t, "o": float(c["o"]), "h": float(c["h"]),
                    "l": float(c["l"]), "c": float(c["c"]), "v": float(c["v"]),
                })
        days_sorted = sorted(by_day.keys())
        if len(days_sorted) < 20:
            continue

        # Daily liquidity check
        daily_vols = [sum(b["v"] for b in by_day[d]) for d in days_sorted]
        daily_tovs = [sum(b["c"] * b["v"] for b in by_day[d]) / 1e7 for d in days_sorted]
        if statistics.mean(daily_vols[-20:]) < AVG_VOL20_MIN or statistics.mean(daily_tovs[-20:]) < AVG_TOV_CR_MIN:
            continue

        # Build 15m ATR14 and Vol20 sequentially
        flat_bars = []
        for d in days_sorted:
            for b in by_day[d]:
                flat_bars.append((d, b))
        trs = []
        vols = []
        for idx, (d, b) in enumerate(flat_bars):
            pc = flat_bars[idx - 1][1]["c"] if idx > 0 else b["o"]
            tr = max(b["h"] - b["l"], abs(b["h"] - pc), abs(b["l"] - pc))
            trs.append(tr)
            vols.append(b["v"])
            b["atr14"] = sum(trs[max(0, idx - 13):idx + 1]) / min(len(trs), 14)
            b["vol20"] = sum(vols[max(0, idx - 20):idx]) / max(min(idx, 20), 1) if idx > 0 else b["v"]

        for di in range(1, len(days_sorted)):
            prev_d, cur_d = days_sorted[di - 1], days_sorted[di]
            pb, cb = by_day[prev_d], by_day[cur_d]
            if len(pb) < 10 or len(cb) < 10:
                continue
            pdh = max(b["h"] for b in pb)
            pdl = min(b["l"] for b in pb)
            all_dates.add(cur_d)
            stock_days.append((sym, cur_d, pdh, pdl, cb))

    dates_sorted = sorted(all_dates)
    split_idx = int(len(dates_sorted) * 0.55)
    is_dates = set(dates_sorted[:split_idx])
    oos_dates = set(dates_sorted[split_idx:])

    variants = {
        "V_Reclaim_1.25R": [],
        "V_Reclaim_2.0R": [],
        "V_Reclaim_VWAP_1.25R": [],
        "V_Reclaim_VWAP_2.0R": [],
        "V_FVG_2.0R": [],
    }

    for sym, d, pdh, pdl, cb in stock_days:
        # Compute VWAP across cur day
        cum_tpv, cum_v = 0.0, 0.0
        for b in cb:
            tp = (b["h"] + b["l"] + b["c"]) / 3.0
            cum_tpv += tp * b["v"]
            cum_v += b["v"]
            b["vwap"] = (cum_tpv / cum_v) if cum_v > 0 else b["c"]

        taken = set()
        for i in range(1, len(cb)):
            b = cb[i]
            t = b["t"]
            if not ("09:30" <= t <= "11:30"):
                continue
            atr, v20 = b["atr14"], b["vol20"]
            if atr <= 0 or v20 <= 0:
                continue
            vr = b["v"] / v20
            rng = b["h"] - b["l"]
            if rng <= 0 or (b["c"] * b["v"]) < 10_000_000 or vr < 1.5:
                continue
            if rng < 0.5 * atr or (rng / max(b["c"], 1.0)) < 0.0045:
                continue

            min_sw = max(0.0012 * b["c"], 0.12 * atr)
            # Multi-bar sweep (lookback 0..3 bars including current): swept PDH/PDL and NOW closes back inside!
            lb_start = max(0, i - 3)
            win = cb[lb_start:i + 1]
            max_h = max(x["h"] for x in win)
            min_l = min(x["l"] for x in win)

            # Bearish BSL sweep: prior/current bar swept above PDH by min_sw, current bar closes bearish back below PDH
            is_short = (max_h > pdh and (max_h - pdh) >= min_sw and b["c"] < pdh and b["c"] <= b["o"])
            # Ensure we didn't ALREADY reclaim on an earlier bar in the window
            if is_short and i > 0 and cb[i - 1]["c"] < pdh and cb[i - 1]["h"] <= pdh:
                # only if current bar itself swept OR previous bar was still above PDH
                if b["h"] <= pdh:
                    is_short = False

            is_long = (pdl > 0 and min_l < pdl and (pdl - min_l) >= min_sw and b["c"] > pdl and b["c"] >= b["o"])
            if is_long and i > 0 and cb[i - 1]["c"] > pdl and cb[i - 1]["l"] >= pdl:
                if b["l"] >= pdl:
                    is_long = False

            if not (is_short or is_long):
                continue

            side = "SHORT" if is_short else "LONG"
            ep = b["c"]
            sl = (max_h + 0.35 * atr) if side == "SHORT" else (min_l - 0.35 * atr)
            rp = abs(sl - ep) / ep
            if not (0.003 <= rp <= 0.025):
                continue

            sweep_depth = ((max_h - pdh) if side == "SHORT" else (pdl - min_l)) / atr
            score = vr * (1.0 + sweep_depth)

            # 1) Reclaim 1.25R & 2.0R (No Wick, No VWAP)
            if "R125" not in taken:
                tgt125 = (ep - 1.25 * (sl - ep)) if side == "SHORT" else (ep + 1.25 * (ep - sl))
                out, r = sim_trade(cb, i + 1, side, ep, sl, tgt125)
                if out != "SKIP":
                    variants["V_Reclaim_1.25R"].append({"d": d, "t": t, "sym": sym, "r_mult": r, "outcome": out, "score": score})
                    tgt2 = (ep - 2.0 * (sl - ep)) if side == "SHORT" else (ep + 2.0 * (ep - sl))
                    out2, r2 = sim_trade(cb, i + 1, side, ep, sl, tgt2)
                    variants["V_Reclaim_2.0R"].append({"d": d, "t": t, "sym": sym, "r_mult": r2, "outcome": out2, "score": score})
                    taken.add("R125")

            # 2) Reclaim + Stock VWAP alignment (No Wick)
            vwap_ok = (ep < b["vwap"]) if side == "SHORT" else (ep > b["vwap"])
            if vwap_ok and "VWAP" not in taken:
                tgt125 = (ep - 1.25 * (sl - ep)) if side == "SHORT" else (ep + 1.25 * (ep - sl))
                out, r = sim_trade(cb, i + 1, side, ep, sl, tgt125)
                if out != "SKIP":
                    variants["V_Reclaim_VWAP_1.25R"].append({"d": d, "t": t, "sym": sym, "r_mult": r, "outcome": out, "score": score})
                    tgt2 = (ep - 2.0 * (sl - ep)) if side == "SHORT" else (ep + 2.0 * (ep - sl))
                    out2, r2 = sim_trade(cb, i + 1, side, ep, sl, tgt2)
                    variants["V_Reclaim_VWAP_2.0R"].append({"d": d, "t": t, "sym": sym, "r_mult": r2, "outcome": out2, "score": score})
                    taken.add("VWAP")

            # 3) FluxCharts FVG Entry (Sweep + Displacement FVG + Retrace into FVG + 2.0R)
            if "FVG" not in taken and i >= 2:
                # Look for FVG formed on bar i or i+1..i+2 after sweep
                fvg_found = False
                for fi in range(i, min(i + 3, len(cb))):
                    if fi < 2:
                        continue
                    if side == "SHORT" and cb[fi - 2]["l"] > cb[fi]["h"]:
                        fvg_lo, fvg_hi = cb[fi]["h"], cb[fi - 2]["l"]
                        # Wait for retrace into FVG within next 4 bars
                        for ri in range(fi + 1, min(fi + 5, len(cb))):
                            if cb[ri]["t"] > "12:30":
                                break
                            if cb[ri]["h"] >= fvg_lo and cb[ri]["l"] <= max_h:
                                ep_f = min(fvg_lo + 0.25 * (fvg_hi - fvg_lo), max_h)
                                sl_f = max_h + 0.2 * atr
                                if ep_f < sl_f and 0.002 <= (sl_f - ep_f) / ep_f <= 0.025:
                                    tgt_f = ep_f - 2.0 * (sl_f - ep_f)
                                    out_f, r_f = sim_trade(cb, ri, "SHORT", ep_f, sl_f, tgt_f)
                                    if out_f != "SKIP":
                                        variants["V_FVG_2.0R"].append({"d": d, "t": cb[ri]["t"], "sym": sym, "r_mult": r_f, "outcome": out_f, "score": score})
                                        taken.add("FVG")
                                        fvg_found = True
                                        break
                        if fvg_found:
                            break
                    elif side == "LONG" and cb[fi - 2]["h"] < cb[fi]["l"]:
                        fvg_lo, fvg_hi = cb[fi - 2]["h"], cb[fi]["l"]
                        for ri in range(fi + 1, min(fi + 5, len(cb))):
                            if cb[ri]["t"] > "12:30":
                                break
                            if cb[ri]["l"] <= fvg_hi and cb[ri]["h"] >= min_l:
                                ep_f = max(fvg_hi - 0.25 * (fvg_hi - fvg_lo), min_l)
                                sl_f = min_l - 0.2 * atr
                                if ep_f > sl_f and 0.002 <= (ep_f - sl_f) / ep_f <= 0.025:
                                    tgt_f = ep_f + 2.0 * (ep_f - sl_f)
                                    out_f, r_f = sim_trade(cb, ri, "LONG", ep_f, sl_f, tgt_f)
                                    if out_f != "SKIP":
                                        variants["V_FVG_2.0R"].append({"d": d, "t": cb[ri]["t"], "sym": sym, "r_mult": r_f, "outcome": out_f, "score": score})
                                        taken.add("FVG")
                                        fvg_found = True
                                        break
                        if fvg_found:
                            break

    report = {"total_sessions": len(dates_sorted), "is_sessions": len(is_dates), "oos_sessions": len(oos_dates), "results": {}}
    for name, trs in variants.items():
        capped = cap_top2_per_bar(trs)
        is_t = [t for t in capped if t["d"] in is_dates]
        oos_t = [t for t in capped if t["d"] in oos_dates]
        report["results"][name] = {
            "IS": summarize(is_t, len(is_dates)),
            "OOS": summarize(oos_t, len(oos_dates)),
            "ALL": summarize(capped, len(dates_sorted)),
        }
        print(f"{name:22s} | IS: {report['results'][name]['IS']} \n{'':22s} | OOS: {report['results'][name]['OOS']}")

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print("Saved:", OUT_PATH)


if __name__ == "__main__":
    main()
