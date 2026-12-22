"""
Large-Dataset Backtest: Liquidity Sweep V1 (Old vs Tightened + 1.5R/Auto-BE)
Universe: Full 1,006 liquid NSE stocks (data/universe_filtered.json)
Corpus:   data/ohlcv_15m/*.json (~127 trading sessions, 2026-03-27 to 2026-10-01)
Splits:   First 55% sessions = In-Sample (Train) | Last 45% sessions = Out-of-Sample (Holdout)
Friction: 0.07% round-trip MIS intraday cost (matching strategy_live_tracker.py MIS_COST)
R-def:    R = Net PnL / Initial Cash Risk (where Initial Cash Risk = |Entry - Initial SL| / Entry * Capital)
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
OUT_PATH = os.path.join(BASE_DIR, "data", "backtest_lsv1_tightened_1006.json")

MIS_COST = 0.0007  # 0.07% round-trip intraday cost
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


def summarize_trades(trades: List[Dict[str, Any]], total_days: int) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {
            "trades": 0, "calls_per_week": 0.0, "win_rate": 0.0, "wilson_ci": [0.0, 0.0],
            "pf": 0.0, "exp_r": 0.0, "exp_ci": [0.0, 0.0], "max_dd_r": 0.0,
            "net_r": 0.0, "targets": 0, "be_exits": 0, "sl_hits": 0, "eod_exits": 0,
        }
    rs = [t["r_mult"] for t in trades]
    wins = sum(1 for r in rs if r > 0)
    gw = sum(r for r in rs if r > 0)
    gl = abs(sum(r for r in rs if r < 0))
    pf = round((gw / gl) if gl > 0 else (99.0 if gw > 0 else 0.0), 2)
    exp_r, ci_lo, ci_hi = mean_ci(rs)
    eq, peak, max_dd = 0.0, 0.0, 0.0
    for r in rs:
        eq += r
        if eq > peak:
            peak = eq
        dd = peak - eq
        if dd > max_dd:
            max_dd = dd
    weeks = max(total_days / 5.0, 1.0)
    return {
        "trades": n,
        "calls_per_week": round(n / weeks, 2),
        "win_rate": round(wins / n * 100.0, 2),
        "wilson_ci": list(wilson_ci(wins, n)),
        "pf": pf,
        "exp_r": exp_r,
        "exp_ci": [ci_lo, ci_hi],
        "max_dd_r": round(max_dd, 2),
        "net_r": round(sum(rs), 2),
        "targets": sum(1 for t in trades if t["exit_reason"] == "TARGET"),
        "be_exits": sum(1 for t in trades if t["exit_reason"] == "BE_EXIT"),
        "sl_hits": sum(1 for t in trades if t["exit_reason"] == "SL"),
        "eod_exits": sum(1 for t in trades if t["exit_reason"] == "EOD"),
    }


def load_universe() -> List[str]:
    if os.path.exists(UNIVERSE_PATH):
        data = json.load(open(UNIVERSE_PATH, "r", encoding="utf-8"))
        if isinstance(data, list):
            return [str(x.get("symbol") if isinstance(x, dict) else x).strip().upper() for x in data if x]
        if isinstance(data, dict) and "symbols" in data:
            return [str(s).strip().upper() for s in data["symbols"]]
    return [os.path.splitext(os.path.basename(p))[0].upper() for p in glob.glob(os.path.join(OHLCV_DIR, "*.json"))]


def simulate_variant(
    sym_sessions: Dict[str, List[Tuple[str, List[Dict[str, Any]]]]],
    all_days: List[str],
    train_days: set,
    oos_days: set,
    tight_wick: bool,
    opp_wick_max: Optional[float],
    dir_close: bool,
    rr_target: float,
    use_auto_be: bool,
) -> Dict[str, Any]:
    trades_is: List[Dict[str, Any]] = []
    trades_oos: List[Dict[str, Any]] = []

    for sym, sess_list in sym_sessions.items():
        # Rolling 20-bar ATR14 and Vol20 across consecutive 15m bars
        prev_c: Optional[float] = None
        tr_hist: List[float] = []
        vol_hist: List[float] = []
        daily_vols: List[float] = []
        daily_tovs: List[float] = []
        pdh: Optional[float] = None
        pdl: Optional[float] = None

        for day, bars in sess_list:
            # Check liquidity gate on prior 20 days
            liq_ok = False
            if len(daily_vols) >= 10:
                avg_v = sum(daily_vols[-20:]) / len(daily_vols[-20:])
                avg_t = sum(daily_tovs[-20:]) / len(daily_tovs[-20:])
                liq_ok = (avg_v >= AVG_VOL20_MIN and avg_t >= AVG_TOV_CR_MIN)

            entered_today = False
            for idx, b in enumerate(bars):
                o, h, l, c, v = b["o"], b["h"], b["l"], b["c"], b["v"]
                tr = max(h - l, abs(h - prev_c) if prev_c is not None else 0.0, abs(l - prev_c) if prev_c is not None else 0.0)
                prev_c = c
                tr_hist.append(tr)
                vol_hist.append(v)
                if len(tr_hist) > 14:
                    tr_hist.pop(0)
                if len(vol_hist) > 21:
                    vol_hist.pop(0)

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
                if tight_wick and (rng < 0.6 * atr or (rng / max(c, 1.0)) < 0.005):
                    continue

                hi_wick = (h - max(o, c)) / rng
                lo_wick = (min(o, c) - l) / rng
                min_sw = max(0.0015 * c, 0.15 * atr) if tight_wick else 0.0

                is_short = (h > pdh and (h - pdh) >= min_sw and c < pdh and hi_wick >= 0.70)
                is_long = (pdl > 0 and l < pdl and (pdl - l) >= min_sw and c > pdl and lo_wick >= 0.70)
                if tight_wick:
                    if opp_wick_max is not None:
                        is_short = is_short and (lo_wick <= opp_wick_max)
                        is_long = is_long and (hi_wick <= opp_wick_max)
                    if dir_close:
                        is_short = is_short and (c <= o) and ((c - l) / rng <= 0.30)
                        is_long = is_long and (c >= o) and ((h - c) / rng <= 0.30)

                if not (is_short or is_long):
                    continue

                side = "SHORT" if is_short else "LONG"
                ep = c
                init_sl = (h + 0.5 * atr) if is_short else (l - 0.5 * atr)
                rp = abs(init_sl - ep) / ep if ep > 0 else 0.0
                if not (0.003 <= rp <= 0.025):
                    continue

                tgt = (ep - rr_target * (init_sl - ep)) if is_short else (ep + rr_target * (ep - init_sl))
                sl = init_sl
                r_dist = abs(ep - init_sl)
                be_trig = min(0.8 * r_dist, 0.0075 * ep)
                be_armed = False

                ex, ex_reason = None, "EOD"
                last_bar = None
                for fb in bars[idx + 1:]:
                    if fb["hhmm"] > "15:00":
                        break
                    last_bar = fb
                    if is_short:
                        if fb["h"] >= sl:
                            ex, ex_reason = sl, ("BE_EXIT" if be_armed else "SL")
                            break
                        if fb["l"] <= tgt:
                            ex, ex_reason = tgt, "TARGET"
                            break
                        if use_auto_be and not be_armed and (ep - fb["l"]) >= be_trig:
                            be_armed = True
                            sl = round(ep * (1.0 - MIS_COST), 2)
                    else:
                        if fb["l"] <= sl:
                            ex, ex_reason = sl, ("BE_EXIT" if be_armed else "SL")
                            break
                        if fb["h"] >= tgt:
                            ex, ex_reason = tgt, "TARGET"
                            break
                        if use_auto_be and not be_armed and (fb["h"] - ep) >= be_trig:
                            be_armed = True
                            sl = round(ep * (1.0 + MIS_COST), 2)

                if ex is None:
                    ex = last_bar["c"] if last_bar is not None else ep
                    ex_reason = "EOD"

                raw_ret = ((ep - ex) / ep) if is_short else ((ex - ep) / ep)
                net_ret = raw_ret - MIS_COST
                r_mult = net_ret / rp
                tr_rec = {"day": day, "sym": sym, "side": side, "r_mult": r_mult, "exit_reason": ex_reason}
                if day in train_days:
                    trades_is.append(tr_rec)
                elif day in oos_days:
                    trades_oos.append(tr_rec)
                entered_today = True

            # Update daily stats & PDH/PDL
            if bars:
                pdh = max(b["h"] for b in bars)
                pdl = min(b["l"] for b in bars)
                d_vol = sum(b["v"] for b in bars)
                d_tov = sum(b["c"] * b["v"] for b in bars) / 1e7
                daily_vols.append(d_vol)
                daily_tovs.append(d_tov)

    return {
        "TRAIN": summarize_trades(trades_is, len(train_days)),
        "OOS": summarize_trades(trades_oos, len(oos_days)),
        "ALL": summarize_trades(trades_is + trades_oos, len(all_days)),
    }


def main():
    universe = load_universe()
    sym_sessions: Dict[str, List[Tuple[str, List[Dict[str, Any]]]]] = {}
    all_days_set = set()

    for sym in universe:
        fp = os.path.join(OHLCV_DIR, f"{sym}.json")
        if not os.path.exists(fp):
            continue
        try:
            raw = json.load(open(fp, "r", encoding="utf-8"))
            candles = raw.get("candles", [])
        except Exception:
            continue
        by_day: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for row in candles:
            if len(row) < 6:
                continue
            dt = str(row[0])
            day, hhmm = dt[:10], dt[11:16]
            if hhmm < "09:15" or hhmm > "15:15":
                continue
            by_day[day].append({"hhmm": hhmm, "o": float(row[1]), "h": float(row[2]), "l": float(row[3]), "c": float(row[4]), "v": float(row[5])})
            all_days_set.add(day)
        if by_day:
            sym_sessions[sym] = [(d, by_day[d]) for d in sorted(by_day.keys())]

    all_days = sorted(all_days_set)
    split_idx = int(len(all_days) * 0.55)
    train_days = set(all_days[:split_idx])
    oos_days = set(all_days[split_idx:])

    variants = {
        "V1_OLD_20R_NO_BE": dict(tight_wick=False, opp_wick_max=None, dir_close=False, rr_target=2.0, use_auto_be=False),
        "V1_OLD_15R_AUTO_BE": dict(tight_wick=False, opp_wick_max=None, dir_close=False, rr_target=1.5, use_auto_be=True),
        "V1_TIGHTENED_15R_AUTO_BE": dict(tight_wick=True, opp_wick_max=0.15, dir_close=True, rr_target=1.5, use_auto_be=True),
        "V1_TIGHTENED_20R_AUTO_BE": dict(tight_wick=True, opp_wick_max=0.15, dir_close=True, rr_target=2.0, use_auto_be=True),
        "V1_TIGHTENED_125R_AUTO_BE": dict(tight_wick=True, opp_wick_max=0.15, dir_close=True, rr_target=1.25, use_auto_be=True),
        "V1_TIGHTENED_NO_OPP_15R_BE": dict(tight_wick=True, opp_wick_max=None, dir_close=True, rr_target=1.5, use_auto_be=True),
    }

    results = {
        "meta": {
            "stocks_loaded": len(sym_sessions),
            "total_sessions": len(all_days),
            "date_range": [all_days[0], all_days[-1]],
            "train_sessions": len(train_days),
            "oos_sessions": len(oos_days),
            "friction_rt_pct": MIS_COST * 100.0,
            "r_definition": "R = Net PnL / Initial Cash Risk",
        },
        "variants": {},
    }

    for name, cfg in variants.items():
        results["variants"][name] = simulate_variant(sym_sessions, all_days, train_days, oos_days, **cfg)

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print(f"Loaded {len(sym_sessions)} stocks over {len(all_days)} sessions ({all_days[0]}..{all_days[-1]})")
    for name, res in results["variants"].items():
        tr, oos = res["TRAIN"], res["OOS"]
        print(f"\n[{name}]")
        print(f"  TRAIN: N={tr['trades']} ({tr['calls_per_week']}/wk) WR={tr['win_rate']}% CI={tr['wilson_ci']} PF={tr['pf']} E(R)={tr['exp_r']} CI={tr['exp_ci']} NetR={tr['net_r']} DD={tr['max_dd_r']}R")
        print(f"  OOS  : N={oos['trades']} ({oos['calls_per_week']}/wk) WR={oos['win_rate']}% CI={oos['wilson_ci']} PF={oos['pf']} E(R)={oos['exp_r']} CI={oos['exp_ci']} NetR={oos['net_r']} DD={oos['max_dd_r']}R | TGT={oos['targets']} BE={oos['be_exits']} SL={oos['sl_hits']} EOD={oos['eod_exits']}")


if __name__ == "__main__":
    main()
