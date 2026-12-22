"""
GB – PDH/PDL Order Flow Strategy Grid Backtest
Tests 27 combinations:
  - Footprint Timeframe: 1m, 5m, 10m
  - Entry Confirmation: 1m_breakout, footprint, both
  - Exit Method: fixed_2r, opp_liq, trailing_sl
Across the 1,313-stock 1-minute corpus (data/ohlcv_1m_tape14) with
strict In-Sample / Out-of-Sample split, NSE intraday friction (0.08% RT),
95% Wilson CI on Win Rate, and 95% CI on Expectancy E(R).
"""
import json
import math
import os
import statistics
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAPE_DIR = os.path.join(BASE_DIR, "data", "ohlcv_1m_tape14")
UNIVERSE_PATH = os.path.join(BASE_DIR, "data", "universe_filtered.json")
OUT_PATH = os.path.join(BASE_DIR, "data", "backtest_pdh_pdl_orderflow.json")

INTRADAY_FRICTION_PCT = 0.0008  # 0.08% round-trip (STT 0.025% sell + brokerage + exch + GST + slippage)
RISK_PER_TRADE_PCT = 0.005      # 0.5% capital risk per trade
MAX_TRADES_PER_DAY = 3


def wilson_ci(wins: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return (max(0.0, (center - half) * 100.0), min(100.0, (center + half) * 100.0))


def mean_ci(vals: List[float], z: float = 1.96) -> Tuple[float, float, float]:
    n = len(vals)
    if n == 0:
        return (0.0, 0.0, 0.0)
    m = sum(vals) / n
    if n < 2:
        return (m, m, m)
    sd = statistics.stdev(vals)
    se = sd / math.sqrt(n)
    return (m, m - z * se, m + z * se)


def load_eligible_symbols() -> set:
    if not os.path.exists(UNIVERSE_PATH):
        return set()
    u = json.load(open(UNIVERSE_PATH, encoding="utf-8"))
    stocks = u.get("stocks") or u.get("passed") or []
    syms = set()
    for s in stocks:
        if isinstance(s, str):
            syms.add(s.upper())
        elif isinstance(s, dict):
            sym = (s.get("symbol") or s.get("name") or "").upper()
            if sym:
                syms.add(sym)
    return syms


def parse_sessions(candles: List[List[Any]]) -> Dict[str, List[Dict[str, Any]]]:
    sessions: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    prev_c = None
    cur_day = None
    cvd = 0.0
    for row in candles:
        if len(row) < 6:
            continue
        dt_str, o, h, l, c, v = str(row[0]), float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5])
        day = dt_str[:10]
        hhmm = dt_str[11:16]
        if hhmm < "09:15" or hhmm > "15:30":
            continue
        if day != cur_day:
            cur_day = day
            prev_c = None
            cvd = 0.0
        # 1-minute tick rule delta
        if prev_c is not None and c > prev_c:
            delta = v
        elif prev_c is not None and c < prev_c:
            delta = -v
        elif c > o:
            delta = v
        elif c < o:
            delta = -v
        else:
            delta = 0.0
        cvd += delta
        prev_c = c
        sessions[day].append({
            "dt": dt_str,
            "hhmm": hhmm,
            "min": int(hhmm[:2]) * 60 + int(hhmm[3:5]),
            "o": o, "h": h, "l": l, "c": c, "v": v,
            "delta": delta, "cvd": cvd,
        })
    return dict(sessions)


def aggregate_tf(bars_1m: List[Dict[str, Any]], tf_min: int) -> List[Dict[str, Any]]:
    if tf_min == 1:
        return [dict(b, poc=b["c"], sub_1m=[b]) for b in bars_1m]
    buckets: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for b in bars_1m:
        bucket_idx = (b["min"] - (9 * 60 + 15)) // tf_min
        if bucket_idx < 0:
            continue
        buckets[bucket_idx].append(b)
    out = []
    for k in sorted(buckets.keys()):
        sub = buckets[k]
        if not sub:
            continue
        poc_bar = max(sub, key=lambda x: x["v"])
        out.append({
            "dt": sub[-1]["dt"],
            "hhmm": sub[-1]["hhmm"],
            "min": sub[-1]["min"],
            "o": sub[0]["o"],
            "h": max(x["h"] for x in sub),
            "l": min(x["l"] for x in sub),
            "c": sub[-1]["c"],
            "v": sum(x["v"] for x in sub),
            "delta": sum(x["delta"] for x in sub),
            "cvd": sub[-1]["cvd"],
            "poc": poc_bar["c"],
            "sub_1m": sub,
        })
    return out


def compute_daily_stats(sessions: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Dict[str, float]]:
    days = sorted(sessions.keys())
    daily = {}
    prev_close = None
    trs: List[float] = []
    vols: List[float] = []
    for d in days:
        bars = sessions[d]
        if len(bars) < 60:
            continue
        hi = max(b["h"] for b in bars)
        lo = min(b["l"] for b in bars)
        cl = bars[-1]["c"]
        vol = sum(b["v"] for b in bars)
        turnover = vol * cl
        tr = max(hi - lo, abs(hi - prev_close) if prev_close else 0.0, abs(lo - prev_close) if prev_close else 0.0)
        trs.append(tr)
        vols.append(vol)
        atr14 = sum(trs[-14:]) / len(trs[-14:])
        avg_vol = sum(vols[-20:]) / len(vols[-20:])
        atr_pct = (atr14 / cl * 100.0) if cl > 0 else 0.0
        prev_ret_pct = ((cl - prev_close) / prev_close * 100.0) if prev_close and prev_close > 0 else 0.0
        daily[d] = {
            "hi": hi, "lo": lo, "cl": cl, "vol": vol,
            "turnover": turnover, "atr_pct": atr_pct, "avg_vol": avg_vol,
            "prev_ret_pct": prev_ret_pct,
        }
        prev_close = cl
    return daily


def simulate_trade(
    side: str,
    entry_px: float,
    sl_px: float,
    entry_min: int,
    bars_1m: List[Dict[str, Any]],
    exit_mode: str,
    opp_target: Optional[float],
) -> Optional[Tuple[float, str]]:
    risk_per_share = abs(entry_px - sl_px)
    if risk_per_share <= 0 or entry_px <= 0:
        return None
    # Reject tiny noise stops (< 0.12% of price) or huge stops (> 2.5%)
    risk_pct = risk_per_share / entry_px
    if risk_pct < 0.0012 or risk_pct > 0.025:
        return None

    if exit_mode == "fixed_2r":
        target_px = entry_px + 2.0 * risk_per_share if side == "LONG" else entry_px - 2.0 * risk_per_share
    elif exit_mode == "opp_liq" and opp_target is not None:
        if side == "LONG" and opp_target > entry_px + 0.5 * risk_per_share:
            target_px = opp_target
        elif side == "SHORT" and opp_target < entry_px - 0.5 * risk_per_share:
            target_px = opp_target
        else:
            target_px = entry_px + 2.0 * risk_per_share if side == "LONG" else entry_px - 2.0 * risk_per_share
    else:
        target_px = entry_px + 5.0 * risk_per_share if side == "LONG" else entry_px - 5.0 * risk_per_share

    trail_sl = sl_px
    exit_px = None
    reason = "EOD"

    for b in bars_1m:
        if b["min"] <= entry_min:
            continue
        if b["min"] >= 15 * 60 + 15:  # 15:15 IST EOD exit
            exit_px = b["c"]
            reason = "EOD"
            break

        if side == "LONG":
            if b["l"] <= trail_sl:
                exit_px = trail_sl
                reason = "SL"
                break
            if exit_mode != "trailing_sl" and b["h"] >= target_px:
                exit_px = target_px
                reason = "TARGET"
                break
            if exit_mode == "trailing_sl":
                # Once +1R reached, move to breakeven; at +1.5R trail 1R behind high
                if b["h"] >= entry_px + 1.5 * risk_per_share:
                    trail_sl = max(trail_sl, b["h"] - 1.0 * risk_per_share)
                elif b["h"] >= entry_px + 1.0 * risk_per_share:
                    trail_sl = max(trail_sl, entry_px)
        else:
            if b["h"] >= trail_sl:
                exit_px = trail_sl
                reason = "SL"
                break
            if exit_mode != "trailing_sl" and b["l"] <= target_px:
                exit_px = target_px
                reason = "TARGET"
                break
            if exit_mode == "trailing_sl":
                if b["l"] <= entry_px - 1.5 * risk_per_share:
                    trail_sl = min(trail_sl, b["l"] + 1.0 * risk_per_share)
                elif b["l"] <= entry_px - 1.0 * risk_per_share:
                    trail_sl = min(trail_sl, entry_px)

    if exit_px is None:
        last_b = [b for b in bars_1m if b["min"] > entry_min]
        if not last_b:
            return None
        exit_px = last_b[-1]["c"]

    gross_pnl = (exit_px - entry_px) if side == "LONG" else (entry_px - exit_px)
    friction = entry_px * INTRADAY_FRICTION_PCT
    net_r = (gross_pnl - friction) / risk_per_share
    return (net_r, reason)


def run_backtest():
    eligible = load_eligible_symbols()
    files = sorted(f for f in os.listdir(TAPE_DIR) if f.endswith(".json"))
    print(f"Found {len(files)} tape files; universe eligible set={len(eligible)}")

    # Pre-load sessions & daily stats once for speed
    stock_data = []
    all_dates_set = set()
    for fname in files:
        sym = fname[:-5].upper()
        if eligible and sym not in eligible:
            continue
        try:
            raw = json.load(open(os.path.join(TAPE_DIR, fname), encoding="utf-8"))
            candles = raw.get("candles") or []
            if len(candles) < 300:
                continue
            sessions = parse_sessions(candles)
            daily = compute_daily_stats(sessions)
            if len(daily) < 4:
                continue
            stock_data.append((sym, sessions, daily))
            all_dates_set.update(daily.keys())
        except Exception:
            continue

    all_dates = sorted(all_dates_set)
    split_idx = int(len(all_dates) * 0.6)
    is_dates = set(all_dates[:split_idx])
    oos_dates = set(all_dates[split_idx:])
    print(f"Loaded {len(stock_data)} stocks across {len(all_dates)} sessions (IS={len(is_dates)}d, OOS={len(oos_dates)}d)")

    # Generate candidate signals per TF first, then evaluate entry_mode x exit_mode
    tfs = [1, 5, 10]
    entry_modes = ["1m_breakout", "footprint", "both"]
    exit_modes = ["fixed_2r", "opp_liq", "trailing_sl"]

    results = []
    for tf in tfs:
        # Collect raw setups for this timeframe
        # Each setup: (day, sym, entry_min, side, entry_px, sl_px, opp_target, has_breakout, has_footprint, bars_1m)
        setups_by_combo: Dict[str, List[Tuple[str, float]]] = {
            f"{em}|{xm}": [] for em in entry_modes for xm in exit_modes
        }
        daily_trade_pool: Dict[Tuple[str, str, str], List[Tuple[int, str, float, float, Optional[float], List[Dict[str, Any]]]]] = defaultdict(list)

        for sym, sessions, daily in stock_data:
            days = sorted(daily.keys())
            for idx in range(1, len(days)):
                prev_d = days[idx - 1]
                cur_d = days[idx]
                ps = daily[prev_d]
                # Stock selection filters (using prior day known values - no lookahead)
                if ps["cl"] <= 100.0:
                    continue
                if ps["avg_vol"] < 800000:
                    continue
                if not (1.5 <= ps["atr_pct"] <= 6.0):
                    continue
                if ps["turnover"] < 5e7:  # ₹5 Cr
                    continue
                if abs(ps["prev_ret_pct"]) > 7.0:  # exclude overextended
                    continue

                bars_1m = sessions.get(cur_d, [])
                if len(bars_1m) < 60:
                    continue
                pdh, pdl, pdc = ps["hi"], ps["lo"], ps["cl"]
                or_bars = [b for b in bars_1m if b["min"] < 9 * 60 + 30]
                if not or_bars:
                    continue
                orh = max(b["h"] for b in or_bars)
                orl = min(b["l"] for b in or_bars)

                tf_bars = aggregate_tf(bars_1m, tf)
                if len(tf_bars) < 25:
                    continue

                vols = [b["v"] for b in tf_bars]
                # Scan after 09:30 IST up to 14:30 IST
                for i in range(10, len(tf_bars) - 1):
                    b = tf_bars[i]
                    if b["min"] < 9 * 60 + 30 or b["min"] > 14 * 60 + 30:
                        continue
                    rng = b["h"] - b["l"]
                    if rng <= 0:
                        continue
                    med_vol = statistics.median(vols[max(0, i - 20):i])
                    vol_surge = med_vol > 0 and b["v"] >= 1.5 * med_vol

                    upper_wick = b["h"] - max(b["o"], b["c"])
                    lower_wick = min(b["o"], b["c"]) - b["l"]

                    # Short at PDH
                    if b["h"] > pdh and b["c"] < pdh and upper_wick >= 0.45 * rng:
                        sl_px = b["h"] * 1.0005
                        # Footprint confirmation: seller absorption (vol surge + negative/exhaustion delta or POC below high)
                        fp_ok = vol_surge and (b["delta"] < 0 or b["poc"] < (b["h"] - 0.3 * rng))
                        # Breakout confirmation: next 1m bar(s) break below rejection low within 5 mins
                        bk_bar = None
                        for nb in bars_1m:
                            if b["min"] < nb["min"] <= b["min"] + 5 and nb["l"] < b["l"]:
                                bk_bar = nb
                                break
                        opp = max(pdl, orl) if orl < b["l"] else pdl

                        if bk_bar is not None:
                            daily_trade_pool[(cur_d, "1m_breakout", sym)].append((bk_bar["min"], "SHORT", b["l"], sl_px, opp, bars_1m))
                        if fp_ok:
                            daily_trade_pool[(cur_d, "footprint", sym)].append((b["min"], "SHORT", b["c"], sl_px, opp, bars_1m))
                        if fp_ok and bk_bar is not None:
                            daily_trade_pool[(cur_d, "both", sym)].append((bk_bar["min"], "SHORT", b["l"], sl_px, opp, bars_1m))
                        break  # max 1 setup per stock per day

                    # Long at PDL
                    elif b["l"] < pdl and b["c"] > pdl and lower_wick >= 0.45 * rng:
                        sl_px = b["l"] * 0.9995
                        fp_ok = vol_surge and (b["delta"] > 0 or b["poc"] > (b["l"] + 0.3 * rng))
                        bk_bar = None
                        for nb in bars_1m:
                            if b["min"] < nb["min"] <= b["min"] + 5 and nb["h"] > b["h"]:
                                bk_bar = nb
                                break
                        opp = min(pdh, orh) if orh > b["h"] else pdh

                        if bk_bar is not None:
                            daily_trade_pool[(cur_d, "1m_breakout", sym)].append((bk_bar["min"], "LONG", b["h"], sl_px, opp, bars_1m))
                        if fp_ok:
                            daily_trade_pool[(cur_d, "footprint", sym)].append((b["min"], "LONG", b["c"], sl_px, opp, bars_1m))
                        if fp_ok and bk_bar is not None:
                            daily_trade_pool[(cur_d, "both", sym)].append((bk_bar["min"], "LONG", b["h"], sl_px, opp, bars_1m))
                        break

        # Cap to MAX_TRADES_PER_DAY chronologically per (day, entry_mode)
        for em in entry_modes:
            day_list: Dict[str, List[Tuple[int, str, float, float, Optional[float], List[Dict[str, Any]]]]] = defaultdict(list)
            for (d, e_m, _sym), items in daily_trade_pool.items():
                if e_m == em:
                    day_list[d].extend(items)
            for d, items in day_list.items():
                items.sort(key=lambda x: x[0])
                for t_min, side, e_px, sl_px, opp, b1m in items[:MAX_TRADES_PER_DAY]:
                    for xm in exit_modes:
                        sim = simulate_trade(side, e_px, sl_px, t_min, b1m, xm, opp)
                        if sim is not None:
                            setups_by_combo[f"{em}|{xm}"].append((d, sim[0]))

        for em in entry_modes:
            for xm in exit_modes:
                trades = setups_by_combo[f"{em}|{xm}"]
                for split_name, dset in (("IS", is_dates), ("OOS", oos_dates), ("ALL", all_dates_set)):
                    rs = [r for d, r in trades if d in dset]
                    n = len(rs)
                    wins = sum(1 for r in rs if r > 0)
                    wr = (wins / n * 100.0) if n else 0.0
                    w_lo, w_hi = wilson_ci(wins, n)
                    er, er_lo, er_hi = mean_ci(rs)
                    gp = sum(r for r in rs if r > 0)
                    gl = abs(sum(r for r in rs if r < 0))
                    pf = (gp / gl) if gl > 0 else (99.0 if gp > 0 else 0.0)
                    # Max drawdown in R
                    eq = 0.0
                    peak = 0.0
                    max_dd = 0.0
                    for r in rs:
                        eq += r
                        if eq > peak:
                            peak = eq
                        dd = peak - eq
                        if dd > max_dd:
                            max_dd = dd
                    net_pct = sum(rs) * (RISK_PER_TRADE_PCT * 100.0)
                    results.append({
                        "tf": f"{tf}m",
                        "entry": em,
                        "exit": xm,
                        "split": split_name,
                        "trades": n,
                        "win_rate": round(wr, 2),
                        "wilson_ci": [round(w_lo, 2), round(w_hi, 2)],
                        "pf": round(pf, 2),
                        "exp_r": round(er, 3),
                        "exp_ci": [round(er_lo, 3), round(er_hi, 3)],
                        "max_dd_r": round(max_dd, 2),
                        "net_profit_pct": round(net_pct, 2),
                    })

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump({"dates": all_dates, "is_dates": sorted(is_dates), "oos_dates": sorted(oos_dates), "results": results}, f, indent=2)

    oos_rows = [r for r in results if r["split"] == "OOS"]
    oos_rows.sort(key=lambda x: (x["exp_r"], x["pf"]), reverse=True)
    print("\n=== TOP 10 OUT-OF-SAMPLE COMBINATIONS (sorted by E(R)) ===")
    print(f"{'TF':<4} {'Entry':<12} {'Exit':<12} {'N':>4} {'WR% (95% CI)':<20} {'PF':>5} {'E(R) (95% CI)':<22} {'DD(R)':>6} {'Net%':>6}")
    for r in oos_rows[:10]:
        ci_w = f"{r['win_rate']:.1f}% [{r['wilson_ci'][0]:.1f}-{r['wilson_ci'][1]:.1f}]"
        ci_e = f"{r['exp_r']:+.3f} [{r['exp_ci'][0]:+.2f},{r['exp_ci'][1]:+.2f}]"
        print(f"{r['tf']:<4} {r['entry']:<12} {r['exit']:<12} {r['trades']:>4} {ci_w:<20} {r['pf']:>5.2f} {ci_e:<22} {r['max_dd_r']:>6.2f} {r['net_profit_pct']:>+6.2f}%")


if __name__ == "__main__":
    run_backtest()
