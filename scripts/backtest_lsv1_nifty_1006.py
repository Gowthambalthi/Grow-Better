"""
Nifty Index Alignment + VWAP + News-Gap Filter Backtest on Tightened Liquidity Sweep V1
Universe: 1,066 NSE stocks (data/ohlcv_15m/*.json) + NIFTYBEES.json as live Nifty 50 15m proxy
Splits:   First 55% sessions (Train, Mar-Jun) | Last 45% sessions (OOS, Jul-Oct)
Exits:    1.25R Target + Auto-BE @ min(0.8R, 0.75%) | 0.07% MIS friction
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
OUT_PATH = os.path.join(BASE_DIR, "data", "backtest_lsv1_nifty_1006.json")

MIS_COST = 0.0007
AVG_VOL20_MIN = 500_000
AVG_TOV_CR_MIN = 25.0


def wilson_ci(wins: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    if n == 0: return (0.0, 0.0)
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return (round(max(0.0, (center - half) * 100.0), 2), round(min(100.0, (center + half) * 100.0), 2))


def mean_ci(vals: List[float], z: float = 1.96) -> Tuple[float, float, float]:
    n = len(vals)
    if n == 0: return (0.0, 0.0, 0.0)
    m = sum(vals) / n
    if n < 2: return (round(m, 4), round(m, 4), round(m, 4))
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
        eq += r; peak = max(peak, eq); max_dd = max(max_dd, peak - eq)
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


def load_nifty_map() -> Dict[Tuple[str, str], Dict[str, float]]:
    fp = os.path.join(OHLCV_DIR, "NIFTYBEES.json")
    candles = json.load(open(fp, "r", encoding="utf-8")).get("candles", [])
    by_day = defaultdict(list)
    for row in candles:
        if len(row) < 6: continue
        dt = str(row[0]); day, hhmm = dt[:10], dt[11:16]
        if "09:15" <= hhmm <= "15:15":
            by_day[day].append({"hhmm": hhmm, "o": float(row[1]), "h": float(row[2]), "l": float(row[3]), "c": float(row[4]), "v": float(row[5])})
    nmap: Dict[Tuple[str, str], Dict[str, float]] = {}
    prev_close = None
    for day in sorted(by_day.keys()):
        bars = by_day[day]
        cum_pv = cum_v = 0.0
        for b in bars:
            tp = (b["h"] + b["l"] + b["c"]) / 3.0
            cum_pv += tp * b["v"]
            cum_v += b["v"]
            vwap = cum_pv / cum_v if cum_v > 0 else b["c"]
            chg_pct = ((b["c"] - prev_close) / prev_close * 100.0) if prev_close else 0.0
            nmap[(day, b["hhmm"])] = {"c": b["c"], "vwap": vwap, "chg_pct": chg_pct}
        if bars:
            prev_close = bars[-1]["c"]
    return nmap


def load_universe() -> List[str]:
    if os.path.exists(UNIVERSE_PATH):
        data = json.load(open(UNIVERSE_PATH, "r", encoding="utf-8"))
        if isinstance(data, list):
            return [str(x.get("symbol") if isinstance(x, dict) else x).strip().upper() for x in data if x]
    return [os.path.splitext(os.path.basename(p))[0].upper() for p in glob.glob(os.path.join(OHLCV_DIR, "*.json"))]


def run_mode(sym_sessions, nmap, all_days, train_days, oos_days, use_vwap: bool, nifty_mode: str, max_gap_pct: Optional[float]) -> Dict[str, Any]:
    trades_is, trades_oos = [], []
    for sym, sess_list in sym_sessions.items():
        prev_c = None
        tr_hist, vol_hist, daily_vols, daily_tovs = [], [], [], []
        pdh = pdl = prev_day_c = None
        for day, bars in sess_list:
            liq_ok = False
            if len(daily_vols) >= 10:
                liq_ok = (sum(daily_vols[-20:]) / len(daily_vols[-20:]) >= AVG_VOL20_MIN and sum(daily_tovs[-20:]) / len(daily_tovs[-20:]) >= AVG_TOV_CR_MIN)
            day_open = bars[0]["o"] if bars else 0.0
            gap_pct = abs(day_open - prev_day_c) / prev_day_c * 100.0 if (prev_day_c and day_open) else 0.0

            cum_pv = cum_v = 0.0
            entered_today = False
            for idx, b in enumerate(bars):
                o, h, l, c, v = b["o"], b["h"], b["l"], b["c"], b["v"]
                tp = (h + l + c) / 3.0
                cum_pv += tp * v; cum_v += v
                vwap = cum_pv / cum_v if cum_v > 0 else c
                tr = max(h - l, abs(h - prev_c) if prev_c is not None else 0.0, abs(l - prev_c) if prev_c is not None else 0.0)
                prev_c = c
                tr_hist.append(tr); vol_hist.append(v)
                if len(tr_hist) > 14: tr_hist.pop(0)
                if len(vol_hist) > 21: vol_hist.pop(0)

                if entered_today or not liq_ok or pdh is None or pdl is None: continue
                if b["hhmm"] < "09:30" or b["hhmm"] > "11:30": continue
                if len(tr_hist) < 14 or len(vol_hist) < 21: continue
                if max_gap_pct is not None and gap_pct > max_gap_pct: continue

                atr = sum(tr_hist) / 14.0
                v20 = sum(vol_hist[:-1]) / 20.0
                vr = v / max(v20, 1.0)
                rng = h - l
                if atr <= 0 or vr < 1.5 or rng <= 0 or (c * v) < 10_000_000: continue
                if rng < 0.6 * atr or (rng / max(c, 1.0)) < 0.005: continue

                hi_wick = (h - max(o, c)) / rng
                lo_wick = (min(o, c) - l) / rng
                min_sw = max(0.0015 * c, 0.15 * atr)
                is_short = (h > pdh and (h - pdh) >= min_sw and c < pdh and c <= o and hi_wick >= 0.70 and lo_wick <= 0.15 and (c - l) / rng <= 0.30)
                is_long = (pdl > 0 and l < pdl and (pdl - l) >= min_sw and c > pdl and c >= o and lo_wick >= 0.70 and hi_wick <= 0.15 and (h - c) / rng <= 0.30)
                if use_vwap:
                    is_short = is_short and (c < vwap)
                    is_long = is_long and (c > vwap)

                if nifty_mode != "NONE":
                    ni = nmap.get((day, b["hhmm"]))
                    if not ni:
                        continue
                    if nifty_mode == "NIFTY_CHG":
                        is_short = is_short and (ni["chg_pct"] <= 0.10)
                        is_long = is_long and (ni["chg_pct"] >= -0.10)
                    elif nifty_mode == "NIFTY_VWAP":
                        is_short = is_short and (ni["c"] < ni["vwap"])
                        is_long = is_long and (ni["c"] > ni["vwap"])

                if not (is_short or is_long): continue
                ep = c
                init_sl = (h + 0.5 * atr) if is_short else (l - 0.5 * atr)
                rp = abs(init_sl - ep) / ep if ep > 0 else 0.0
                if not (0.003 <= rp <= 0.025): continue

                tgt = (ep - 1.25 * (init_sl - ep)) if is_short else (ep + 1.25 * (ep - init_sl))
                sl = init_sl
                be_trig = min(0.8 * abs(ep - init_sl), 0.0075 * ep)
                be_armed = False
                ex, last_bar = None, None
                for fb in bars[idx + 1:]:
                    if fb["hhmm"] > "15:00": break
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
                (trades_is if day in train_days else trades_oos).append({"r_mult": r_mult})
                entered_today = True

            if bars:
                pdh = max(b["h"] for b in bars); pdl = min(b["l"] for b in bars); prev_day_c = bars[-1]["c"]
                daily_vols.append(sum(b["v"] for b in bars)); daily_tovs.append(sum(b["c"] * b["v"] for b in bars) / 1e7)

    return {"TRAIN": summarize(trades_is, len(train_days)), "OOS": summarize(trades_oos, len(oos_days)), "ALL": summarize(trades_is + trades_oos, len(all_days))}


def main():
    nmap = load_nifty_map()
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

    configs = {
        "TIGHT_NO_VWAP_NO_NIFTY": dict(use_vwap=False, nifty_mode="NONE", max_gap_pct=None),
        "TIGHT_PLUS_VWAP": dict(use_vwap=True, nifty_mode="NONE", max_gap_pct=None),
        "TIGHT_PLUS_NIFTY_CHG": dict(use_vwap=False, nifty_mode="NIFTY_CHG", max_gap_pct=None),
        "TIGHT_VWAP_PLUS_NIFTY_CHG": dict(use_vwap=True, nifty_mode="NIFTY_CHG", max_gap_pct=None),
        "TIGHT_VWAP_PLUS_NIFTY_VWAP": dict(use_vwap=True, nifty_mode="NIFTY_VWAP", max_gap_pct=None),
        "TIGHT_VWAP_NIFTY_NO_BIG_GAP": dict(use_vwap=True, nifty_mode="NIFTY_VWAP", max_gap_pct=2.0),
    }
    out = {}
    for name, cfg in configs.items():
        res = run_mode(sym_sessions, nmap, all_days, train_days, oos_days, **cfg)
        out[name] = res
        tr, oos, al = res["TRAIN"], res["OOS"], res["ALL"]
        print(f"\n[{name}]")
        print(f"  TRAIN: N={tr['trades']} ({tr['calls_per_week']}/wk) WR={tr['win_rate']}% PF={tr['pf']} NetR={tr['net_r']} DD={tr['max_dd_r']}R")
        print(f"  OOS  : N={oos['trades']} ({oos['calls_per_week']}/wk) WR={oos['win_rate']}% PF={oos['pf']} NetR={oos['net_r']} DD={oos['max_dd_r']}R")
        print(f"  ALL  : N={al['trades']} ({al['calls_per_week']}/wk) WR={al['win_rate']}% PF={al['pf']} NetR={al['net_r']} DD={al['max_dd_r']}R")
    json.dump(out, open(OUT_PATH, "w", encoding="utf-8"), indent=2)


if __name__ == "__main__":
    main()
