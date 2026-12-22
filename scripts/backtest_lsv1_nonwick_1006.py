"""
Non-Wick Confirmation Backtest on Liquidity Sweep (1,066 NSE Stocks, 138 Sessions)
Tests YouTube/SMC non-wick confirmations (VWAP, MSS, 2-Bar CISD Displacement, Relaxed Wick + VWAP/MSS)
all using 1.25R Target + Auto-BE @ min(0.8R, 0.75%) and 0.07% MIS friction.
"""
import glob
import json
import math
import os
import statistics
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OHLCV_DIR = os.path.join(BASE_DIR, "data", "ohlcv_15m")
UNIVERSE_PATH = os.path.join(BASE_DIR, "data", "universe_filtered.json")
OUT_PATH = os.path.join(BASE_DIR, "data", "backtest_lsv1_nonwick_1006.json")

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
        return {"trades": 0, "calls_per_week": 0.0, "win_rate": 0.0, "wilson_ci": [0.0, 0.0], "pf": 0.0, "exp_r": 0.0, "exp_ci": [0.0, 0.0], "max_dd_r": 0.0, "net_r": 0.0}
    rs = [t["r_mult"] for t in trades]
    wins = sum(1 for r in rs if r > 0)
    gw = sum(r for r in rs if r > 0)
    gl = abs(sum(r for r in rs if r < 0))
    pf = round((gw / gl) if gl > 0 else (99.0 if gw > 0 else 0.0), 2)
    exp_r, ci_lo, ci_hi = mean_ci(rs)
    eq, peak, max_dd = 0.0, 0.0, 0.0
    for r in rs:
        eq += r
        peak = max(peak, eq)
        max_dd = max(max_dd, peak - eq)
    return {
        "trades": n,
        "calls_per_week": round(n / max(total_days / 5.0, 1.0), 2),
        "win_rate": round(wins / n * 100.0, 2),
        "wilson_ci": list(wilson_ci(wins, n)),
        "pf": pf,
        "exp_r": exp_r,
        "exp_ci": [ci_lo, ci_hi],
        "max_dd_r": round(max_dd, 2),
        "net_r": round(sum(rs), 2),
    }


def load_universe() -> List[str]:
    if os.path.exists(UNIVERSE_PATH):
        data = json.load(open(UNIVERSE_PATH, "r", encoding="utf-8"))
        if isinstance(data, list):
            return [str(x.get("symbol") if isinstance(x, dict) else x).strip().upper() for x in data if x]
    return [os.path.splitext(os.path.basename(p))[0].upper() for p in glob.glob(os.path.join(OHLCV_DIR, "*.json"))]


def run_mode(sym_sessions, all_days, train_days, oos_days, mode: str) -> Dict[str, Any]:
    trades_is, trades_oos = [], []
    for sym, sess_list in sym_sessions.items():
        prev_c = None
        tr_hist, vol_hist, daily_vols, daily_tovs = [], [], [], []
        pdh = pdl = None
        for day, bars in sess_list:
            liq_ok = False
            if len(daily_vols) >= 10:
                liq_ok = (sum(daily_vols[-20:]) / len(daily_vols[-20:]) >= AVG_VOL20_MIN and sum(daily_tovs[-20:]) / len(daily_tovs[-20:]) >= AVG_TOV_CR_MIN)

            cum_pv = 0.0
            cum_v = 0.0
            entered_today = False
            for idx, b in enumerate(bars):
                o, h, l, c, v = b["o"], b["h"], b["l"], b["c"], b["v"]
                tp = (h + l + c) / 3.0
                cum_pv += tp * v
                cum_v += v
                vwap = cum_pv / cum_v if cum_v > 0 else c

                tr = max(h - l, abs(h - prev_c) if prev_c is not None else 0.0, abs(l - prev_c) if prev_c is not None else 0.0)
                prev_c = c
                tr_hist.append(tr)
                vol_hist.append(v)
                if len(tr_hist) > 14: tr_hist.pop(0)
                if len(vol_hist) > 21: vol_hist.pop(0)

                if entered_today or not liq_ok or pdh is None or pdl is None:
                    continue
                if b["hhmm"] < "09:30" or b["hhmm"] > "11:30":
                    continue
                if len(tr_hist) < 14 or len(vol_hist) < 21:
                    continue

                atr = sum(tr_hist) / 14.0
                v20 = sum(vol_hist[:-1]) / 20.0
                vr = v / max(v20, 1.0)
                rng = h - l
                if atr <= 0 or vr < 1.5 or rng <= 0 or (c * v) < 10_000_000:
                    continue
                if rng < 0.6 * atr or (rng / max(c, 1.0)) < 0.005:
                    continue

                hi_wick = (h - max(o, c)) / rng
                lo_wick = (min(o, c) - l) / rng
                min_sw = max(0.0015 * c, 0.15 * atr)
                prev2_lo = min(bars[idx - 1]["l"], bars[idx - 2]["l"]) if idx >= 2 else bars[idx - 1]["l"]
                prev2_hi = max(bars[idx - 1]["h"], bars[idx - 2]["h"]) if idx >= 2 else bars[idx - 1]["h"]

                is_short = is_long = False
                sl_extreme = None

                if mode == "TIGHT_125R_BE":
                    is_short = (h > pdh and (h - pdh) >= min_sw and c < pdh and c <= o and hi_wick >= 0.70 and lo_wick <= 0.15 and (c - l) / rng <= 0.30)
                    is_long = (pdl > 0 and l < pdl and (pdl - l) >= min_sw and c > pdl and c >= o and lo_wick >= 0.70 and hi_wick <= 0.15 and (h - c) / rng <= 0.30)
                elif mode == "TIGHT_PLUS_VWAP":
                    is_short = (h > pdh and (h - pdh) >= min_sw and c < pdh and c <= o and hi_wick >= 0.70 and lo_wick <= 0.15 and c < vwap)
                    is_long = (pdl > 0 and l < pdl and (pdl - l) >= min_sw and c > pdl and c >= o and lo_wick >= 0.70 and hi_wick <= 0.15 and c > vwap)
                elif mode == "WICK50_PLUS_VWAP":
                    is_short = (h > pdh and (h - pdh) >= min_sw and c < pdh and c <= o and hi_wick >= 0.50 and c < vwap)
                    is_long = (pdl > 0 and l < pdl and (pdl - l) >= min_sw and c > pdl and c >= o and lo_wick >= 0.50 and c > vwap)
                elif mode == "WICK50_PLUS_MSS":
                    if idx < 1: continue
                    is_short = (h > pdh and (h - pdh) >= min_sw and c < pdh and c <= o and hi_wick >= 0.50 and c < prev2_lo)
                    is_long = (pdl > 0 and l < pdl and (pdl - l) >= min_sw and c > pdl and c >= o and lo_wick >= 0.50 and c > prev2_hi)
                elif mode == "NO_WICK_CISD_2BAR":
                    if idx < 1: continue
                    pb = bars[idx - 1]
                    # Bar 1 broke & closed beyond PDH/PDL (no wick needed); Bar 2 is strong CISD closing back inside + past Bar 1 open
                    is_short = (pb["h"] > pdh and pb["c"] > pdh and (pb["h"] - pdh) >= min_sw and c < pdh and c < pb["o"] and c <= o and c < vwap)
                    is_long = (pdl > 0 and pb["l"] < pdl and pb["c"] < pdl and (pdl - pb["l"]) >= min_sw and c > pdl and c > pb["o"] and c >= o and c > vwap)
                    if is_short:
                        sl_extreme = max(h, pb["h"])
                    elif is_long:
                        sl_extreme = min(l, pb["l"])

                if not (is_short or is_long):
                    continue

                side = "SHORT" if is_short else "LONG"
                ep = c
                ext = sl_extreme if sl_extreme is not None else (h if is_short else l)
                init_sl = (ext + 0.5 * atr) if is_short else (ext - 0.5 * atr)
                rp = abs(init_sl - ep) / ep if ep > 0 else 0.0
                if not (0.003 <= rp <= 0.025):
                    continue

                tgt = (ep - 1.25 * (init_sl - ep)) if is_short else (ep + 1.25 * (ep - init_sl))
                sl = init_sl
                be_trig = min(0.8 * abs(ep - init_sl), 0.0075 * ep)
                be_armed = False
                ex, last_bar = None, None
                for fb in bars[idx + 1:]:
                    if fb["hhmm"] > "15:00":
                        break
                    last_bar = fb
                    if is_short:
                        if fb["h"] >= sl: ex = sl; break
                        if fb["l"] <= tgt: ex = tgt; break
                        if not be_armed and (ep - fb["l"]) >= be_trig:
                            be_armed = True; sl = round(ep * (1.0 - MIS_COST), 2)
                    else:
                        if fb["l"] <= sl: ex = sl; break
                        if fb["h"] >= tgt: ex = tgt; break
                        if not be_armed and (fb["h"] - ep) >= be_trig:
                            be_armed = True; sl = round(ep * (1.0 + MIS_COST), 2)
                if ex is None:
                    ex = last_bar["c"] if last_bar is not None else ep
                raw_ret = ((ep - ex) / ep) if is_short else ((ex - ep) / ep)
                r_mult = (raw_ret - MIS_COST) / rp
                rec = {"r_mult": r_mult}
                (trades_is if day in train_days else trades_oos).append(rec)
                entered_today = True

            if bars:
                pdh = max(b["h"] for b in bars)
                pdl = min(b["l"] for b in bars)
                daily_vols.append(sum(b["v"] for b in bars))
                daily_tovs.append(sum(b["c"] * b["v"] for b in bars) / 1e7)

    return {"TRAIN": summarize(trades_is, len(train_days)), "OOS": summarize(trades_oos, len(oos_days)), "ALL": summarize(trades_is + trades_oos, len(all_days))}


def main():
    universe = load_universe()
    sym_sessions = {}
    all_days_set = set()
    for sym in universe:
        fp = os.path.join(OHLCV_DIR, f"{sym}.json")
        if not os.path.exists(fp): continue
        try:
            candles = json.load(open(fp, "r", encoding="utf-8")).get("candles", [])
        except Exception:
            continue
        by_day = defaultdict(list)
        for row in candles:
            if len(row) < 6: continue
            dt = str(row[0]); day, hhmm = dt[:10], dt[11:16]
            if "09:15" <= hhmm <= "15:15":
                by_day[day].append({"hhmm": hhmm, "o": float(row[1]), "h": float(row[2]), "l": float(row[3]), "c": float(row[4]), "v": float(row[5])})
                all_days_set.add(day)
        if by_day:
            sym_sessions[sym] = [(d, by_day[d]) for d in sorted(by_day.keys())]

    all_days = sorted(all_days_set)
    split_idx = int(len(all_days) * 0.55)
    train_days, oos_days = set(all_days[:split_idx]), set(all_days[split_idx:])

    modes = ["TIGHT_125R_BE", "TIGHT_PLUS_VWAP", "WICK50_PLUS_VWAP", "WICK50_PLUS_MSS", "NO_WICK_CISD_2BAR"]
    out = {"stocks": len(sym_sessions), "sessions": len(all_days), "modes": {}}
    for m in modes:
        out["modes"][m] = run_mode(sym_sessions, all_days, train_days, oos_days, m)
        tr, oos = out["modes"][m]["TRAIN"], out["modes"][m]["OOS"]
        print(f"\n[{m}]")
        print(f"  TRAIN: N={tr['trades']} ({tr['calls_per_week']}/wk) WR={tr['win_rate']}% CI={tr['wilson_ci']} PF={tr['pf']} E(R)={tr['exp_r']} CI={tr['exp_ci']} NetR={tr['net_r']} DD={tr['max_dd_r']}R")
        print(f"  OOS  : N={oos['trades']} ({oos['calls_per_week']}/wk) WR={oos['win_rate']}% CI={oos['wilson_ci']} PF={oos['pf']} E(R)={oos['exp_r']} CI={oos['exp_ci']} NetR={oos['net_r']} DD={oos['max_dd_r']}R")

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)


if __name__ == "__main__":
    main()
