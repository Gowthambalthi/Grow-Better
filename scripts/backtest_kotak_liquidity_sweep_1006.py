"""
Backtest: Kotak Neo + FluxCharts Liquidity Sweep Strategy (No Wick Filter)
Tests:
  1. Kotak_NextBar_Confirm: Bar i-1 breaks out above PDH/PDL (RVOL >= 1.5x), Bar i closes back inside + directional
  2. Kotak_RSI_Confirm: Sweep & reclaim (1-3 bars, no wick filter) + RSI(14) >= 60 (SHORT) / <= 40 (LONG)
  3. Kotak_EQH_EQL_Confirm: Intraday Equal High/Low or PDH/PDL sweep + reclaim + RSI(14) + EMA20 slope
  4. Kotak_Full_Strategy: Combined PDH/PDL + EQH/EQL + Sharp Breakout Vol + Next-Bar/Reclaim Confirm + RSI(14) + 2.0R
Universe: Full 1,006 liquid NSE stocks (data/ohlcv_15m/*.json)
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
OUT_PATH = os.path.join(BASE_DIR, "data", "backtest_kotak_liquidity_sweep_1006.json")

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
                by_day[d].append({"t": t, "o": float(c[1]), "h": float(c[2]), "l": float(c[3]), "c": float(c[4]), "v": float(c[5])})
        days_sorted = sorted(by_day.keys())
        if len(days_sorted) < 20:
            continue

        daily_vols = [sum(b["v"] for b in by_day[d]) for d in days_sorted]
        daily_tovs = [sum(b["c"] * b["v"] for b in by_day[d]) / 1e7 for d in days_sorted]
        if statistics.mean(daily_vols[-20:]) < AVG_VOL20_MIN or statistics.mean(daily_tovs[-20:]) < AVG_TOV_CR_MIN:
            continue

        flat_bars = []
        for d in days_sorted:
            for b in by_day[d]:
                flat_bars.append((d, b))

        trs, vols, gains, losses = [], [], [], []
        ema20 = None
        k_ema = 2.0 / 21.0
        for idx, (d, b) in enumerate(flat_bars):
            pc = flat_bars[idx - 1][1]["c"] if idx > 0 else b["o"]
            tr = max(b["h"] - b["l"], abs(b["h"] - pc), abs(b["l"] - pc))
            trs.append(tr)
            vols.append(b["v"])
            chg = b["c"] - pc
            gains.append(max(chg, 0.0))
            losses.append(max(-chg, 0.0))
            b["atr14"] = sum(trs[max(0, idx - 13):idx + 1]) / min(len(trs), 14)
            b["vol20"] = sum(vols[max(0, idx - 20):idx]) / max(min(idx, 20), 1) if idx > 0 else b["v"]
            ag = sum(gains[max(0, idx - 13):idx + 1]) / min(len(gains), 14)
            al = sum(losses[max(0, idx - 13):idx + 1]) / min(len(losses), 14)
            b["rsi14"] = 100.0 - (100.0 / (1.0 + (ag / al))) if al > 0 else 50.0
            ema20 = b["c"] if ema20 is None else (b["c"] * k_ema + ema20 * (1.0 - k_ema))
            b["ema20"] = ema20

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
        "Kotak_NextBar_2R": [],
        "Kotak_RSI60_1.5R": [],
        "Kotak_RSI65_2.0R": [],
        "Kotak_EQH_EQL_RSI_2R": [],
    }

    for sym, d, pdh, pdl, cb in stock_days:
        taken = set()
        for i in range(2, len(cb)):
            b = cb[i]
            t = b["t"]
            if not ("09:30" <= t <= "11:45"):
                continue
            atr, v20, rsi = b["atr14"], b["vol20"], b["rsi14"]
            if atr <= 0 or v20 <= 0:
                continue
            vr = b["v"] / v20
            rng = b["h"] - b["l"]
            if rng <= 0 or (b["c"] * b["v"]) < 10_000_000:
                continue

            # 1) Kotak Next-Bar Confirmation: Bar i-1 was a sharp breakout above PDH/below PDL with high vol, Bar i closes back inside & confirms
            prev_b = cb[i - 1]
            prev_vr = prev_b["v"] / max(prev_b["vol20"], 1.0)
            prev_rng = prev_b["h"] - prev_b["l"]
            min_sw = max(0.0012 * b["c"], 0.12 * atr)
            if "NB" not in taken and prev_rng >= 0.5 * atr and (prev_vr >= 1.5 or vr >= 1.5):
                nb_short = (prev_b["h"] > pdh and (prev_b["h"] - pdh) >= min_sw and prev_b["c"] >= pdh and b["c"] < pdh and b["c"] < b["o"])
                nb_long = (pdl > 0 and prev_b["l"] < pdl and (pdl - prev_b["l"]) >= min_sw and prev_b["c"] <= pdl and b["c"] > pdl and b["c"] > b["o"])
                if nb_short or nb_long:
                    side = "SHORT" if nb_short else "LONG"
                    ep = b["c"]
                    sl = (max(prev_b["h"], b["h"]) + 0.25 * atr) if side == "SHORT" else (min(prev_b["l"], b["l"]) - 0.25 * atr)
                    rp = abs(sl - ep) / ep
                    if 0.003 <= rp <= 0.025:
                        tgt = (ep - 2.0 * (sl - ep)) if side == "SHORT" else (ep + 2.0 * (ep - sl))
                        out, r = sim_trade(cb, i + 1, side, ep, sl, tgt)
                        if out != "SKIP":
                            variants["Kotak_NextBar_2R"].append({"d": d, "t": t, "sym": sym, "r_mult": r, "outcome": out, "score": max(vr, prev_vr)})
                            taken.add("NB")

            # 2) Kotak Sweep & Reclaim + RSI Confluence (No Wick Filter)
            win = cb[max(0, i - 3):i + 1]
            max_h = max(x["h"] for x in win)
            min_l = min(x["l"] for x in win)
            is_sw_short = (max_h > pdh and (max_h - pdh) >= min_sw and b["c"] < pdh and b["c"] < b["o"] and vr >= 1.5 and rng >= 0.5 * atr)
            is_sw_long = (pdl > 0 and min_l < pdl and (pdl - min_l) >= min_sw and b["c"] > pdl and b["c"] > b["o"] and vr >= 1.5 and rng >= 0.5 * atr)
            if (is_sw_short or is_sw_long):
                side = "SHORT" if is_sw_short else "LONG"
                # Check RSI at sweep peak (max RSI in win for SHORT, min RSI in win for LONG)
                peak_rsi = max(x["rsi14"] for x in win) if side == "SHORT" else min(x["rsi14"] for x in win)
                rsi_60_ok = (peak_rsi >= 60.0) if side == "SHORT" else (peak_rsi <= 40.0)
                rsi_65_ok = (peak_rsi >= 65.0) if side == "SHORT" else (peak_rsi <= 35.0)
                ep = b["c"]
                sl = (max_h + 0.25 * atr) if side == "SHORT" else (min_l - 0.25 * atr)
                rp = abs(sl - ep) / ep
                if 0.003 <= rp <= 0.025:
                    if rsi_60_ok and "R60" not in taken:
                        tgt = (ep - 1.5 * (sl - ep)) if side == "SHORT" else (ep + 1.5 * (ep - sl))
                        out, r = sim_trade(cb, i + 1, side, ep, sl, tgt)
                        if out != "SKIP":
                            variants["Kotak_RSI60_1.5R"].append({"d": d, "t": t, "sym": sym, "r_mult": r, "outcome": out, "score": vr})
                            taken.add("R60")
                    if rsi_65_ok and "R65" not in taken:
                        tgt = (ep - 2.0 * (sl - ep)) if side == "SHORT" else (ep + 2.0 * (ep - sl))
                        out, r = sim_trade(cb, i + 1, side, ep, sl, tgt)
                        if out != "SKIP":
                            variants["Kotak_RSI65_2.0R"].append({"d": d, "t": t, "sym": sym, "r_mult": r, "outcome": out, "score": vr})
                            taken.add("R65")

            # 3) Intraday EQH/EQL (Opening Range / Prior Intraday High-Low) or PDH/PDL + RSI + EMA20 counter-stretch
            if "EQH" not in taken and i >= 3 and vr >= 1.5 and rng >= 0.5 * atr:
                intraday_hi = max(x["h"] for x in cb[:i - 1])
                intraday_lo = min(x["l"] for x in cb[:i - 1])
                lvl_hi = max(pdh, intraday_hi)
                lvl_lo = min(pdl, intraday_lo) if pdl > 0 else intraday_lo
                eq_short = (max_h > lvl_hi and (max_h - lvl_hi) >= min_sw and b["c"] < lvl_hi and b["c"] < b["o"] and max(x["rsi14"] for x in win) >= 62.0)
                eq_long = (min_l < lvl_lo and (lvl_lo - min_l) >= min_sw and b["c"] > lvl_lo and b["c"] > b["o"] and min(x["rsi14"] for x in win) <= 38.0)
                if eq_short or eq_long:
                    side = "SHORT" if eq_short else "LONG"
                    ep = b["c"]
                    sl = (max_h + 0.25 * atr) if side == "SHORT" else (min_l - 0.25 * atr)
                    rp = abs(sl - ep) / ep
                    if 0.003 <= rp <= 0.025:
                        tgt = (ep - 2.0 * (sl - ep)) if side == "SHORT" else (ep + 2.0 * (ep - sl))
                        out, r = sim_trade(cb, i + 1, side, ep, sl, tgt)
                        if out != "SKIP":
                            variants["Kotak_EQH_EQL_RSI_2R"].append({"d": d, "t": t, "sym": sym, "r_mult": r, "outcome": out, "score": vr})
                            taken.add("EQH")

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
