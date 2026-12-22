"""
Edge Study on Kotak_EQH_EQL_RSI_2R across 1,006 NSE stocks (IS 55% / OOS 45%)
Slices by:
  - Side (LONG only vs SHORT only vs BOTH)
  - Time window (09:30-10:15 vs 10:15-11:45)
  - Higher-Timeframe Trend Alignment (Daily Close vs Daily EMA20/EMA50)
  - RVOL >= 2.5x & Strong Displacement Body (>= 50% range)
  - Strict Top-1 per day / Top-5 per week calibration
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
OUT_PATH = os.path.join(BASE_DIR, "data", "backtest_kotak_edge_study_1006.json")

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
    }


def sim_trade(bars: List[Dict[str, Any]], start_idx: int, side: str, ep: float, sl: float, tgt: float) -> Tuple[str, float]:
    risk = abs(ep - sl)
    if risk <= 0 or ep <= 0:
        return ("SKIP", 0.0)
    outcome, exit_px = "EOD", ep
    for j in range(start_idx, len(bars)):
        b = bars[j]
        if b["t"] >= "15:00":
            exit_px, outcome = b["c"], "EOD"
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


def cap_top_k_per_day(trades: List[Dict[str, Any]], k: int = 1) -> List[Dict[str, Any]]:
    by_day = defaultdict(list)
    for t in trades:
        by_day[t["d"]].append(t)
    kept = []
    for d in sorted(by_day.keys()):
        kept.extend(sorted(by_day[d], key=lambda x: x["score"], reverse=True)[:k])
    return kept


def main():
    with open(UNIVERSE_PATH, "r", encoding="utf-8") as f:
        u_raw = json.load(f)
    u_syms = {x["symbol"] if isinstance(x, dict) else x for x in (u_raw.get("stocks", u_raw) if isinstance(u_raw, dict) else u_raw)}
    files = sorted(glob.glob(os.path.join(OHLCV_DIR, "*.json")))

    all_dates = set()
    all_raw_trades = []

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
        if len(days_sorted) < 25:
            continue

        daily_vols = [sum(b["v"] for b in by_day[d]) for d in days_sorted]
        daily_tovs = [sum(b["c"] * b["v"] for b in by_day[d]) / 1e7 for d in days_sorted]
        if statistics.mean(daily_vols[-20:]) < AVG_VOL20_MIN or statistics.mean(daily_tovs[-20:]) < AVG_TOV_CR_MIN:
            continue

        # Daily EMA20 for HTF trend context
        daily_closes = [by_day[d][-1]["c"] for d in days_sorted]
        d_ema20 = {}
        ema = None
        k_d = 2.0 / 21.0
        for di, d in enumerate(days_sorted):
            ema = daily_closes[di] if ema is None else (daily_closes[di] * k_d + ema * (1.0 - k_d))
            d_ema20[d] = ema

        flat_bars = [(d, b) for d in days_sorted for b in by_day[d]]
        trs, vols, gains, losses = [], [], [], []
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

        for di in range(1, len(days_sorted)):
            prev_d, cur_d = days_sorted[di - 1], days_sorted[di]
            pb, cb = by_day[prev_d], by_day[cur_d]
            if len(pb) < 10 or len(cb) < 10:
                continue
            pdh = max(b["h"] for b in pb)
            pdl = min(b["l"] for b in pb)
            prev_close = pb[-1]["c"]
            htf_up = prev_close > d_ema20[prev_d]
            all_dates.add(cur_d)

            for i in range(3, len(cb)):
                b = cb[i]
                t = b["t"]
                if not ("09:30" <= t <= "11:45"):
                    continue
                atr, v20 = b["atr14"], b["vol20"]
                if atr <= 0 or v20 <= 0:
                    continue
                vr = b["v"] / v20
                rng = b["h"] - b["l"]
                if rng <= 0 or (b["c"] * b["v"]) < 10_000_000 or vr < 1.5 or rng < 0.5 * atr:
                    continue
                intraday_hi = max(x["h"] for x in cb[:i - 1])
                intraday_lo = min(x["l"] for x in cb[:i - 1])
                lvl_hi = max(pdh, intraday_hi)
                lvl_lo = min(pdl, intraday_lo) if pdl > 0 else intraday_lo
                win = cb[max(0, i - 3):i + 1]
                max_h = max(x["h"] for x in win)
                min_l = min(x["l"] for x in win)
                max_rsi = max(x["rsi14"] for x in win)
                min_rsi = min(x["rsi14"] for x in win)
                min_sw = max(0.0012 * b["c"], 0.12 * atr)

                eq_short = (max_h > lvl_hi and (max_h - lvl_hi) >= min_sw and b["c"] < lvl_hi and b["c"] < b["o"] and max_rsi >= 62.0)
                eq_long = (min_l < lvl_lo and (lvl_lo - min_l) >= min_sw and b["c"] > lvl_lo and b["c"] > b["o"] and min_rsi <= 38.0)
                if not (eq_short or eq_long):
                    continue
                side = "SHORT" if eq_short else "LONG"
                ep = b["c"]
                sl = (max_h + 0.25 * atr) if side == "SHORT" else (min_l - 0.25 * atr)
                rp = abs(sl - ep) / ep
                if not (0.003 <= rp <= 0.025):
                    continue
                tgt = (ep - 2.0 * (sl - ep)) if side == "SHORT" else (ep + 2.0 * (ep - sl))
                out, r = sim_trade(cb, i + 1, side, ep, sl, tgt)
                if out == "SKIP":
                    continue
                body_pct = abs(b["c"] - b["o"]) / rng
                trend_aligned = (htf_up if side == "LONG" else (not htf_up))
                all_raw_trades.append({
                    "d": cur_d, "t": t, "sym": sym, "side": side,
                    "r_mult": r, "outcome": out, "vr": vr, "body_pct": body_pct,
                    "trend_aligned": trend_aligned, "score": vr,
                })
                break

    dates_sorted = sorted(all_dates)
    split_idx = int(len(dates_sorted) * 0.55)
    is_dates = set(dates_sorted[:split_idx])
    oos_dates = set(dates_sorted[split_idx:])

    slices = {
        "ALL_BASE": all_raw_trades,
        "LONG_ONLY": [t for t in all_raw_trades if t["side"] == "LONG"],
        "SHORT_ONLY": [t for t in all_raw_trades if t["side"] == "SHORT"],
        "TIME_0930_1015": [t for t in all_raw_trades if t["t"] <= "10:15"],
        "TIME_1030_1145": [t for t in all_raw_trades if t["t"] >= "10:30"],
        "HTF_TREND_ALIGNED": [t for t in all_raw_trades if t["trend_aligned"]],
        "HTF_COUNTER_TREND": [t for t in all_raw_trades if not t["trend_aligned"]],
        "RVOL_2.5X": [t for t in all_raw_trades if t["vr"] >= 2.5],
        "BODY_50PCT": [t for t in all_raw_trades if t["body_pct"] >= 0.50],
        "TOP1_PER_DAY_ALL": cap_top_k_per_day(all_raw_trades, 1),
        "TOP1_PER_DAY_TREND": cap_top_k_per_day([t for t in all_raw_trades if t["trend_aligned"]], 1),
        "TOP1_PER_DAY_1030": cap_top_k_per_day([t for t in all_raw_trades if t["t"] >= "10:30"], 1),
    }

    report = {}
    for name, trs in slices.items():
        is_t = [t for t in trs if t["d"] in is_dates]
        oos_t = [t for t in trs if t["d"] in oos_dates]
        report[name] = {
            "IS": summarize(is_t, len(is_dates)),
            "OOS": summarize(oos_t, len(oos_dates)),
        }
        print(f"{name:22s} | IS:  PF={report[name]['IS']['pf']:<4} WR={report[name]['IS']['wr']:<5} Exp={report[name]['IS']['exp_r']:+.4f} Net={report[name]['IS']['net_r']:+.1f}R ({report[name]['IS']['calls_pw']}/wk)")
        print(f"{'':22s} | OOS: PF={report[name]['OOS']['pf']:<4} WR={report[name]['OOS']['wr']:<5} Exp={report[name]['OOS']['exp_r']:+.4f} CI={report[name]['OOS']['exp_ci']} Net={report[name]['OOS']['net_r']:+.1f}R ({report[name]['OOS']['calls_pw']}/wk)")

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print("Saved:", OUT_PATH)


if __name__ == "__main__":
    main()
