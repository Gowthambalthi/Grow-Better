"""
Backtest: Top GitHub Liquidity Sweep Models across 1,006 NSE Stocks
Models tested:
  1. GH_ICT_Sweep_MSS_2R      (guillemustafa-ux / sarahleesoffice: Sweep -> MSS break of opposing swing + Displacement Body -> 2.0R)
  2. GH_ICT_Sweep_MSS_FVG_2R  (guillemustafa-ux: Sweep -> MSS -> FVG retrace entry -> 2.0R)
  3. GH_Mayur_EQH_RSI_2R      (MayurMalgear: Equal H/L within 0.3% + 3-bar reclaim + RSI>55/<45 + Vol>Vol20 -> 2.0R)
  4. GH_ICT_SHORT_MSS_2R      (SHORT-only Sweep -> MSS + Displacement -> 2.0R)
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
OUT_PATH = os.path.join(BASE_DIR, "data", "backtest_github_ict_sweep_1006.json")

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


def cap_top2_per_bar(trades: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_bar = defaultdict(list)
    for t in trades:
        by_bar[(t["d"], t["t"])].append(t)
    kept = []
    for k in sorted(by_bar.keys()):
        kept.extend(sorted(by_bar[k], key=lambda x: x["score"], reverse=True)[:2])
    return kept


def main():
    with open(UNIVERSE_PATH, "r", encoding="utf-8") as f:
        u_raw = json.load(f)
    u_syms = {x["symbol"] if isinstance(x, dict) else x for x in (u_raw.get("stocks", u_raw) if isinstance(u_raw, dict) else u_raw)}
    files = sorted(glob.glob(os.path.join(OHLCV_DIR, "*.json")))

    all_dates = set()
    variants = {
        "GH_ICT_Sweep_MSS_2R": [],
        "GH_ICT_Sweep_MSS_FVG_2R": [],
        "GH_Mayur_EQH_RSI_2R": [],
        "GH_ICT_SHORT_MSS_2R": [],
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
        if len(days_sorted) < 25:
            continue

        daily_vols = [sum(b["v"] for b in by_day[d]) for d in days_sorted]
        daily_tovs = [sum(b["c"] * b["v"] for b in by_day[d]) / 1e7 for d in days_sorted]
        if statistics.mean(daily_vols[-20:]) < AVG_VOL20_MIN or statistics.mean(daily_tovs[-20:]) < AVG_TOV_CR_MIN:
            continue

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
            all_dates.add(cur_d)
            taken = set()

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
                if rng <= 0 or (b["c"] * b["v"]) < 10_000_000:
                    continue

                win = cb[max(0, i - 3):i + 1]
                max_h = max(x["h"] for x in win)
                min_l = min(x["l"] for x in win)
                min_sw = max(0.0012 * b["c"], 0.12 * atr)
                body = abs(b["c"] - b["o"])

                # A) GH_ICT_Sweep_MSS_2R: Sweep PDH/PDL within last 3 bars + Displacement Body >= 0.5*ATR breaking opposing 2-bar swing
                opp_swing_lo = min(cb[i - 1]["l"], cb[i - 2]["l"])
                opp_swing_hi = max(cb[i - 1]["h"], cb[i - 2]["h"])
                mss_short = (
                    max_h > pdh and (max_h - pdh) >= min_sw
                    and b["c"] < opp_swing_lo and b["c"] < b["o"]
                    and body >= 0.5 * atr and vr >= 1.5
                )
                mss_long = (
                    pdl > 0 and min_l < pdl and (pdl - min_l) >= min_sw
                    and b["c"] > opp_swing_hi and b["c"] > b["o"]
                    and body >= 0.5 * atr and vr >= 1.5
                )
                if (mss_short or mss_long) and "MSS" not in taken:
                    side = "SHORT" if mss_short else "LONG"
                    ep = b["c"]
                    sl = (max_h + 0.2 * atr) if side == "SHORT" else (min_l - 0.2 * atr)
                    rp = abs(sl - ep) / ep
                    if 0.003 <= rp <= 0.025:
                        tgt = (ep - 2.0 * (sl - ep)) if side == "SHORT" else (ep + 2.0 * (ep - sl))
                        out, r = sim_trade(cb, i + 1, side, ep, sl, tgt)
                        if out != "SKIP":
                            rec = {"d": cur_d, "t": t, "sym": sym, "r_mult": r, "outcome": out, "score": vr}
                            variants["GH_ICT_Sweep_MSS_2R"].append(rec)
                            if side == "SHORT":
                                variants["GH_ICT_SHORT_MSS_2R"].append(rec)
                            taken.add("MSS")

                            # B) Check FVG created on MSS leg (cb[i-2] vs cb[i]) -> limit retrace in next 4 bars
                            if "FVG" not in taken:
                                has_fvg = (cb[i - 2]["l"] > b["h"]) if side == "SHORT" else (cb[i - 2]["h"] < b["l"])
                                if has_fvg:
                                    fvg_lo, fvg_hi = (b["h"], cb[i - 2]["l"]) if side == "SHORT" else (cb[i - 2]["h"], b["l"])
                                    for ri in range(i + 1, min(i + 5, len(cb))):
                                        if cb[ri]["t"] > "12:30":
                                            break
                                        if (side == "SHORT" and cb[ri]["h"] >= fvg_lo) or (side == "LONG" and cb[ri]["l"] <= fvg_hi):
                                            ep_f = (fvg_lo + 0.25 * (fvg_hi - fvg_lo)) if side == "SHORT" else (fvg_hi - 0.25 * (fvg_hi - fvg_lo))
                                            if (side == "SHORT" and ep_f < sl) or (side == "LONG" and ep_f > sl):
                                                rp_f = abs(sl - ep_f) / ep_f
                                                if 0.002 <= rp_f <= 0.025:
                                                    tgt_f = (ep_f - 2.0 * (sl - ep_f)) if side == "SHORT" else (ep_f + 2.0 * (ep_f - sl))
                                                    out_f, r_f = sim_trade(cb, ri, side, ep_f, sl, tgt_f)
                                                    if out_f != "SKIP":
                                                        variants["GH_ICT_Sweep_MSS_FVG_2R"].append({"d": cur_d, "t": cb[ri]["t"], "sym": sym, "r_mult": r_f, "outcome": out_f, "score": vr})
                                                        taken.add("FVG")
                                                        break

                # C) GH_Mayur_EQH_RSI_2R: Equal Highs / Equal Lows within 0.3% in prior bars + 3-bar reclaim + RSI > 55 / < 45 + Vol > Vol20
                if "MAYUR" not in taken and i >= 5 and vr >= 1.2:
                    prior_hs = [x["h"] for x in cb[:i - 1]]
                    prior_ls = [x["l"] for x in cb[:i - 1]]
                    eqh = max(prior_hs)
                    eql = min(prior_ls)
                    has_eqh = sum(1 for x in prior_hs if abs(x - eqh) / eqh <= 0.003) >= 2
                    has_eql = sum(1 for x in prior_ls if abs(x - eql) / eql <= 0.003) >= 2
                    m_short = has_eqh and max_h > eqh and b["c"] < eqh and b["rsi14"] >= 55.0
                    m_long = has_eql and min_l < eql and b["c"] > eql and b["rsi14"] <= 45.0
                    if m_short or m_long:
                        side = "SHORT" if m_short else "LONG"
                        ep = b["c"]
                        sl = (ep + 1.5 * atr) if side == "SHORT" else (ep - 1.5 * atr)
                        rp = abs(sl - ep) / ep
                        if 0.003 <= rp <= 0.025:
                            tgt = (ep - 2.0 * (sl - ep)) if side == "SHORT" else (ep + 2.0 * (ep - sl))
                            out, r = sim_trade(cb, i + 1, side, ep, sl, tgt)
                            if out != "SKIP":
                                variants["GH_Mayur_EQH_RSI_2R"].append({"d": cur_d, "t": t, "sym": sym, "r_mult": r, "outcome": out, "score": vr})
                                taken.add("MAYUR")

    dates_sorted = sorted(all_dates)
    split_idx = int(len(dates_sorted) * 0.55)
    is_dates = set(dates_sorted[:split_idx])
    oos_dates = set(dates_sorted[split_idx:])

    report = {}
    for name, trs in variants.items():
        capped = cap_top2_per_bar(trs)
        is_t = [t for t in capped if t["d"] in is_dates]
        oos_t = [t for t in capped if t["d"] in oos_dates]
        report[name] = {
            "IS": summarize(is_t, len(is_dates)),
            "OOS": summarize(oos_t, len(oos_dates)),
        }
        print(f"{name:25s} | IS:  PF={report[name]['IS']['pf']:<4} WR={report[name]['IS']['wr']:<5} Exp={report[name]['IS']['exp_r']:+.4f} Net={report[name]['IS']['net_r']:+.1f}R ({report[name]['IS']['calls_pw']}/wk)")
        print(f"{'':25s} | OOS: PF={report[name]['OOS']['pf']:<4} WR={report[name]['OOS']['wr']:<5} Exp={report[name]['OOS']['exp_r']:+.4f} CI={report[name]['OOS']['exp_ci']} Net={report[name]['OOS']['net_r']:+.1f}R ({report[name]['OOS']['calls_pw']}/wk)")

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print("Saved:", OUT_PATH)


if __name__ == "__main__":
    main()
