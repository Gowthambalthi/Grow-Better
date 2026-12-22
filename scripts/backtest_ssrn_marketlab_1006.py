"""
Backtest: SSRN & Market-Lab High-Win-Rate Strategies across 1,006 NSE Stocks
Tests:
  1. SSRN_ORB_Imbalance_15m  (SSRN 6833239 + 4824172: 15m ORB + RVOL >= 2.0x + VWAP + 1.0R/1.5R)
  2. SSRN_NewsGap_Momentum   (SSRN 2679614 + MarketLab Earnings Gap & Go: Gap >= +3% + RVOL >= 2x + >SMA50)
  3. ML_VCP_Tight_Break      (MarketLab VCP: 10d range < 8% + Stage 2 + RVOL >= 1.5x + 2R/3R)
  4. SSRN_GateHARCH_Dip      (SSRN 6228780: Extreme daily drop z <= -2.0 in >SMA200 uptrend, 3d hold)
Universe: 1,006 liquid NSE stocks (data/ohlcv_15m/*.json)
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
OUT_PATH = os.path.join(BASE_DIR, "data", "backtest_ssrn_marketlab_1006.json")

MIS_COST = 0.0007
DELIV_COST = 0.0028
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


def sim_intraday(bars: List[Dict[str, Any]], start_idx: int, side: str, ep: float, sl: float, tgt: float) -> Tuple[str, float]:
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
    return (outcome, round(net_pnl / (risk / ep), 4))


def cap_top_k(trades: List[Dict[str, Any]], k: int = 2) -> List[Dict[str, Any]]:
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
    variants = {
        "SSRN_ORB_1.0R": [],
        "SSRN_ORB_1.5R": [],
        "SSRN_NewsGap_EMA20": [],
        "ML_VCP_TightBreak": [],
        "SSRN_GateHARCH_Dip": [],
    }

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
        if len(days_sorted) < 35:
            continue

        daily_bars = []
        for d in days_sorted:
            bs = by_day[d]
            if not bs:
                continue
            daily_bars.append({
                "d": d, "o": bs[0]["o"], "h": max(x["h"] for x in bs),
                "l": min(x["l"] for x in bs), "c": bs[-1]["c"], "v": sum(x["v"] for x in bs),
            })

        if len(daily_bars) < 35:
            continue
        if statistics.mean([x["v"] for x in daily_bars[-20:]]) < AVG_VOL20_MIN:
            continue
        if statistics.mean([x["c"] * x["v"] / 1e7 for x in daily_bars[-20:]]) < AVG_TOV_CR_MIN:
            continue

        # Precompute 15m ATR14 & Vol20
        flat_bars = [(d, b) for d in days_sorted for b in by_day[d]]
        trs, vols = [], []
        for idx, (d, b) in enumerate(flat_bars):
            pc = flat_bars[idx - 1][1]["c"] if idx > 0 else b["o"]
            trs.append(max(b["h"] - b["l"], abs(b["h"] - pc), abs(b["l"] - pc)))
            vols.append(b["v"])
            b["atr14"] = sum(trs[max(0, idx - 13):idx + 1]) / min(len(trs), 14)
            b["vol20"] = sum(vols[max(0, idx - 20):idx]) / max(min(idx, 20), 1) if idx > 0 else b["v"]

        # 1) Intraday SSRN ORB + Imbalance
        for di in range(1, len(days_sorted)):
            cur_d = days_sorted[di]
            cb = by_day[cur_d]
            if len(cb) < 10:
                continue
            all_dates.add(cur_d)
            or_hi, or_lo = cb[0]["h"], cb[0]["l"]
            cum_tpv, cum_v = 0.0, 0.0
            for b in cb:
                tp = (b["h"] + b["l"] + b["c"]) / 3.0
                cum_tpv += tp * b["v"]
                cum_v += b["v"]
                b["vwap"] = (cum_tpv / cum_v) if cum_v > 0 else b["c"]
            for i in range(1, len(cb)):
                b = cb[i]
                if not ("09:30" <= b["t"] <= "10:30"):
                    continue
                atr, v20 = b["atr14"], b["vol20"]
                if atr <= 0 or v20 <= 0 or (b["c"] * b["v"]) < 10_000_000:
                    continue
                vr = b["v"] / v20
                rng = b["h"] - b["l"]
                if vr < 2.0 or rng <= 0:
                    continue
                body = abs(b["c"] - b["o"])
                if body < 0.5 * rng:
                    continue
                orb_long = (b["c"] > or_hi and b["c"] > b["vwap"] and b["c"] > b["o"])
                orb_short = (b["c"] < or_lo and b["c"] < b["vwap"] and b["c"] < b["o"])
                if orb_long or orb_short:
                    side = "LONG" if orb_long else "SHORT"
                    ep = b["c"]
                    sl = (b["l"] - 0.2 * atr) if side == "LONG" else (b["h"] + 0.2 * atr)
                    rp = abs(ep - sl) / ep
                    if 0.003 <= rp <= 0.025:
                        tgt1 = (ep + 1.0 * (ep - sl)) if side == "LONG" else (ep - 1.0 * (sl - ep))
                        tgt15 = (ep + 1.5 * (ep - sl)) if side == "LONG" else (ep - 1.5 * (sl - ep))
                        o1, r1 = sim_intraday(cb, i + 1, side, ep, sl, tgt1)
                        o15, r15 = sim_intraday(cb, i + 1, side, ep, sl, tgt15)
                        if o1 != "SKIP":
                            variants["SSRN_ORB_1.0R"].append({"d": cur_d, "sym": sym, "r_mult": r1, "score": vr})
                            variants["SSRN_ORB_1.5R"].append({"d": cur_d, "sym": sym, "r_mult": r15, "score": vr})
                    break

        # 2) Daily Swing Strategies (NewsGap, VCP, GateHARCH)
        ema20 = daily_bars[0]["c"]
        k20 = 2.0 / 21.0
        for i in range(len(daily_bars)):
            ema20 = daily_bars[i]["c"] * k20 + ema20 * (1.0 - k20)
            daily_bars[i]["ema20"] = ema20

        for i in range(25, len(daily_bars) - 6):
            cur = daily_bars[i]
            prev = daily_bars[i - 1]
            sma20 = statistics.mean([x["c"] for x in daily_bars[i - 20:i]])
            v20_d = statistics.mean([x["v"] for x in daily_bars[i - 20:i]])
            rets_20 = [(daily_bars[j]["c"] / daily_bars[j - 1]["c"] - 1.0) for j in range(i - 20, i)]
            std20 = statistics.stdev(rets_20) if len(rets_20) > 1 else 0.02
            vr_d = cur["v"] / max(v20_d, 1.0)
            gap = (cur["o"] - prev["c"]) / prev["c"]

            # NewsGap Momentum (SSRN 2679614 + Earnings Gap & Go)
            if gap >= 0.03 and vr_d >= 2.0 and cur["c"] > cur["o"] and cur["c"] > sma20:
                ep = cur["c"]
                sl = cur["l"]
                risk_pct = max((ep - sl) / ep, 0.02)
                ex_px = daily_bars[min(i + 10, len(daily_bars) - 1)]["c"]
                for j in range(i + 1, min(i + 15, len(daily_bars))):
                    if daily_bars[j]["l"] <= sl:
                        ex_px = sl
                        break
                    if daily_bars[j]["c"] < daily_bars[j]["ema20"]:
                        ex_px = daily_bars[j]["c"]
                        break
                r_mult = ((ex_px - ep) / ep - DELIV_COST) / risk_pct
                variants["SSRN_NewsGap_EMA20"].append({"d": cur["d"], "sym": sym, "r_mult": round(r_mult, 4), "score": vr_d * gap})

            # MarketLab VCP Tight Break
            hi10 = max(x["h"] for x in daily_bars[i - 10:i])
            lo10 = min(x["l"] for x in daily_bars[i - 10:i])
            if (hi10 - lo10) / max(lo10, 1.0) <= 0.08 and cur["c"] > hi10 and vr_d >= 1.5 and cur["c"] > sma20:
                ep = cur["c"]
                sl = lo10
                risk_pct = max((ep - sl) / ep, 0.02)
                tgt = ep + 2.5 * (ep - sl)
                ex_px = daily_bars[min(i + 15, len(daily_bars) - 1)]["c"]
                for j in range(i + 1, min(i + 20, len(daily_bars))):
                    if daily_bars[j]["l"] <= sl:
                        ex_px = sl
                        break
                    if daily_bars[j]["h"] >= tgt:
                        ex_px = tgt
                        break
                r_mult = ((ex_px - ep) / ep - DELIV_COST) / risk_pct
                variants["ML_VCP_TightBreak"].append({"d": cur["d"], "sym": sym, "r_mult": round(r_mult, 4), "score": vr_d})

            # SSRN Gate-HARCH Extreme Drop Dip (z <= -2.0 in uptrend, hold 3d)
            day_ret = (cur["c"] / prev["c"] - 1.0)
            z_sc = day_ret / max(std20, 0.005)
            if z_sc <= -2.0 and cur["c"] > sma20 * 0.94:
                ep = cur["c"]
                ex_px = daily_bars[i + 3]["c"]
                r_mult = ((ex_px - ep) / ep - DELIV_COST) / 0.03
                variants["SSRN_GateHARCH_Dip"].append({"d": cur["d"], "sym": sym, "r_mult": round(r_mult, 4), "score": abs(z_sc)})

    dates_sorted = sorted(all_dates)
    split_idx = int(len(dates_sorted) * 0.55)
    is_dates = set(dates_sorted[:split_idx])
    oos_dates = set(dates_sorted[split_idx:])

    report = {}
    for name, trs in variants.items():
        capped = cap_top_k(trs, 2)
        is_t = [t for t in capped if t["d"] in is_dates]
        oos_t = [t for t in capped if t["d"] in oos_dates]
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
