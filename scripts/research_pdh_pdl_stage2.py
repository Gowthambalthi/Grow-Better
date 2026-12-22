"""
Stage-2 Rigorous Research Backtest: PDH/PDL Wick Rejection + Order Flow Strategy
Implements:
  - Dynamic rolling stock selection (no lookahead)
  - Chronological Train (IS) / Validation / Out-of-Sample (OOS) splits
  - Raw Signal Analysis (uncapped) + Portfolio Simulation (max 3 trades/day, 0.5% risk)
  - 4 Entry modes: wick_only, wick_1m_breakout, wick_ohlcv_footprint, wick_ohlcv_fp_delta_cvd
  - 4 Exit modes: fixed_1r, fixed_2r, opp_liq, trailing_sl
  - Conservative same-bar SL/Target ambiguity resolution (SL assumed first)
  - Realistic NSE intraday friction: 0.10% RT (brokerage+STT+taxes+spread+slippage)
  - Bull / Bear / Sideways regime breakdown (prior-day NIFTY 20-EMA + 10d return)
  - Outputs: data/pdh_pdl_stage2_trades.csv & data/pdh_pdl_stage2_summary.json
"""
import csv
import json
import math
import os
import statistics
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data", "ohlcv_1m_90d")
NIFTY_PATH = os.path.join(DATA_DIR, "_NIFTY_DAILY.json")
CSV_OUT = os.path.join(BASE_DIR, "data", "pdh_pdl_stage2_trades.csv")
JSON_OUT = os.path.join(BASE_DIR, "data", "pdh_pdl_stage2_summary.json")

TOTAL_FRICTION_RT = 0.0010   # 0.10% round-trip (STT 0.025% + brok/exch/stamp/GST ~0.015% + spread/slippage 0.06%)
RISK_PER_TRADE = 0.005       # 0.5% capital risk per trade
MAX_TRADES_PER_DAY = 3
WARMUP_SESSIONS = 15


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
    se = statistics.stdev(vals) / math.sqrt(n)
    return (m, m - z * se, m + z * se)


def load_nifty_regimes() -> Dict[str, str]:
    if not os.path.exists(NIFTY_PATH):
        return {}
    bars = json.load(open(NIFTY_PATH, encoding="utf-8"))
    bars.sort(key=lambda x: x["date"])
    regimes: Dict[str, str] = {}
    ema20 = None
    k = 2.0 / 21.0
    closes: List[float] = []
    # Compute regime from t-1 close/EMA so day t has zero lookahead
    prev_regime = "SIDEWAYS"
    for b in bars:
        regimes[b["date"]] = prev_regime
        c = float(b["close"])
        closes.append(c)
        ema20 = c if ema20 is None else (c * k + ema20 * (1.0 - k))
        if len(closes) >= 11:
            ret10 = (c - closes[-11]) / closes[-11] * 100.0
            if c > ema20 and ret10 > 1.0:
                prev_regime = "BULL"
            elif c < ema20 and ret10 < -1.0:
                prev_regime = "BEAR"
            else:
                prev_regime = "SIDEWAYS"
    return regimes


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
            "dt": dt_str, "hhmm": hhmm,
            "min": int(hhmm[:2]) * 60 + int(hhmm[3:5]),
            "o": o, "h": h, "l": l, "c": c, "v": v,
            "delta": delta, "cvd": cvd,
        })
    return dict(sessions)


def aggregate_tf(bars_1m: List[Dict[str, Any]], tf_min: int) -> List[Dict[str, Any]]:
    if tf_min == 1:
        return [dict(b, poc=b["c"]) for b in bars_1m]
    buckets: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for b in bars_1m:
        bidx = (b["min"] - (9 * 60 + 15)) // tf_min
        if bidx >= 0:
            buckets[bidx].append(b)
    out = []
    for k in sorted(buckets.keys()):
        sub = buckets[k]
        poc_bar = max(sub, key=lambda x: x["v"])
        out.append({
            "dt": sub[-1]["dt"], "hhmm": sub[-1]["hhmm"], "min": sub[-1]["min"],
            "o": sub[0]["o"],
            "h": max(x["h"] for x in sub),
            "l": min(x["l"] for x in sub),
            "c": sub[-1]["c"],
            "v": sum(x["v"] for x in sub),
            "delta": sum(x["delta"] for x in sub),
            "cvd": sub[-1]["cvd"],
            "poc": poc_bar["c"],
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
        if len(bars) < 100:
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
        prev_ret = ((cl - prev_close) / prev_close * 100.0) if prev_close and prev_close > 0 else 0.0
        daily[d] = {
            "hi": hi, "lo": lo, "cl": cl, "vol": vol,
            "turnover": turnover, "atr_pct": atr_pct, "avg_vol": avg_vol,
            "prev_ret": prev_ret,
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
) -> Optional[Dict[str, Any]]:
    risk_ps = abs(entry_px - sl_px)
    if risk_ps <= 0 or entry_px <= 0:
        return None
    risk_pct = risk_ps / entry_px
    if risk_pct < 0.0012 or risk_pct > 0.025:
        return None

    if exit_mode == "fixed_1r":
        target_px = entry_px + 1.0 * risk_ps if side == "LONG" else entry_px - 1.0 * risk_ps
    elif exit_mode == "fixed_2r":
        target_px = entry_px + 2.0 * risk_ps if side == "LONG" else entry_px - 2.0 * risk_ps
    elif exit_mode == "opp_liq" and opp_target is not None:
        if side == "LONG" and opp_target > entry_px + 0.5 * risk_ps:
            target_px = opp_target
        elif side == "SHORT" and opp_target < entry_px - 0.5 * risk_ps:
            target_px = opp_target
        else:
            target_px = entry_px + 2.0 * risk_ps if side == "LONG" else entry_px - 2.0 * risk_ps
    else:
        target_px = entry_px + 5.0 * risk_ps if side == "LONG" else entry_px - 5.0 * risk_ps

    trail_sl = sl_px
    exit_px = None
    exit_hhmm = None
    reason = "EOD"
    ambiguous_bar = False

    for b in bars_1m:
        if b["min"] <= entry_min:
            continue
        if b["min"] >= 15 * 60 + 15:
            exit_px = b["c"]
            exit_hhmm = b["hhmm"]
            reason = "EOD"
            break

        if side == "LONG":
            hit_sl = b["l"] <= trail_sl
            hit_tp = (exit_mode != "trailing_sl") and (b["h"] >= target_px)
            if hit_sl and hit_tp:
                ambiguous_bar = True
                exit_px = trail_sl  # conservative: SL assumed first
                exit_hhmm = b["hhmm"]
                reason = "SL_AMBIG"
                break
            if hit_sl:
                exit_px = trail_sl
                exit_hhmm = b["hhmm"]
                reason = "SL"
                break
            if hit_tp:
                exit_px = target_px
                exit_hhmm = b["hhmm"]
                reason = "TARGET"
                break
            if exit_mode == "trailing_sl":
                if b["h"] >= entry_px + 1.5 * risk_ps:
                    trail_sl = max(trail_sl, b["h"] - 1.0 * risk_ps)
                elif b["h"] >= entry_px + 1.0 * risk_ps:
                    trail_sl = max(trail_sl, entry_px)
        else:
            hit_sl = b["h"] >= trail_sl
            hit_tp = (exit_mode != "trailing_sl") and (b["l"] <= target_px)
            if hit_sl and hit_tp:
                ambiguous_bar = True
                exit_px = trail_sl  # conservative: SL assumed first
                exit_hhmm = b["hhmm"]
                reason = "SL_AMBIG"
                break
            if hit_sl:
                exit_px = trail_sl
                exit_hhmm = b["hhmm"]
                reason = "SL"
                break
            if hit_tp:
                exit_px = target_px
                exit_hhmm = b["hhmm"]
                reason = "TARGET"
                break
            if exit_mode == "trailing_sl":
                if b["l"] <= entry_px - 1.5 * risk_ps:
                    trail_sl = min(trail_sl, b["l"] + 1.0 * risk_ps)
                elif b["l"] <= entry_px - 1.0 * risk_ps:
                    trail_sl = min(trail_sl, entry_px)

    if exit_px is None:
        rem = [b for b in bars_1m if b["min"] > entry_min]
        if not rem:
            return None
        exit_px = rem[-1]["c"]
        exit_hhmm = rem[-1]["hhmm"]

    gross_pnl = (exit_px - entry_px) if side == "LONG" else (entry_px - exit_px)
    friction = entry_px * TOTAL_FRICTION_RT
    net_r = (gross_pnl - friction) / risk_ps
    gross_r = gross_pnl / risk_ps
    return {
        "exit_px": round(exit_px, 2),
        "exit_hhmm": exit_hhmm,
        "reason": reason,
        "ambiguous": ambiguous_bar,
        "gross_r": round(gross_r, 4),
        "net_r": round(net_r, 4),
    }


def compute_metrics(trades: List[Dict[str, Any]]) -> Dict[str, Any]:
    rs = [t["net_r"] for t in trades]
    n = len(rs)
    if n == 0:
        return {
            "trades": 0, "win_rate": 0.0, "wilson_ci": [0.0, 0.0],
            "pf": 0.0, "exp_r": 0.0, "exp_ci": [0.0, 0.0],
            "avg_win_r": 0.0, "avg_loss_r": 0.0, "max_dd_r": 0.0,
            "net_return_pct": 0.0, "ambiguous_bars": 0,
        }
    wins_list = [r for r in rs if r > 0]
    loss_list = [r for r in rs if r <= 0]
    wins = len(wins_list)
    wr = wins / n * 100.0
    w_lo, w_hi = wilson_ci(wins, n)
    er, er_lo, er_hi = mean_ci(rs)
    gp = sum(wins_list)
    gl = abs(sum(r for r in rs if r < 0))
    pf = (gp / gl) if gl > 0 else (99.0 if gp > 0 else 0.0)
    avg_win = (sum(wins_list) / len(wins_list)) if wins_list else 0.0
    avg_loss = (sum(loss_list) / len(loss_list)) if loss_list else 0.0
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
    net_ret = sum(rs) * (RISK_PER_TRADE * 100.0)
    ambig = sum(1 for t in trades if t.get("ambiguous"))
    return {
        "trades": n,
        "win_rate": round(wr, 2),
        "wilson_ci": [round(w_lo, 2), round(w_hi, 2)],
        "pf": round(pf, 2),
        "exp_r": round(er, 4),
        "exp_ci": [round(er_lo, 4), round(er_hi, 4)],
        "avg_win_r": round(avg_win, 3),
        "avg_loss_r": round(avg_loss, 3),
        "max_dd_r": round(max_dd, 2),
        "net_return_pct": round(net_ret, 2),
        "ambiguous_bars": ambig,
    }


def main():
    regimes = load_nifty_regimes()
    files = sorted(f for f in os.listdir(DATA_DIR) if f.endswith(".json") and not f.startswith("_"))
    print(f"Loading {len(files)} stocks from {DATA_DIR}...")

    stock_data = []
    all_dates_set = set()
    for fname in files:
        sym = fname[:-5].upper()
        try:
            raw = json.load(open(os.path.join(DATA_DIR, fname), encoding="utf-8"))
            candles = raw.get("candles") or []
            if len(candles) < 3000:
                continue
            sessions = parse_sessions(candles)
            daily = compute_daily_stats(sessions)
            if len(daily) < WARMUP_SESSIONS + 10:
                continue
            stock_data.append((sym, sessions, daily))
            all_dates_set.update(daily.keys())
        except Exception:
            continue

    all_dates = sorted(all_dates_set)
    eval_dates = all_dates[WARMUP_SESSIONS:]
    n_eval = len(eval_dates)
    t_end = int(n_eval * 0.40)
    v_end = int(n_eval * 0.70)
    train_dates = set(eval_dates[:t_end])
    val_dates = set(eval_dates[t_end:v_end])
    oos_dates = set(eval_dates[v_end:])

    def get_split(d: str) -> str:
        if d in train_dates:
            return "TRAIN"
        if d in val_dates:
            return "VALIDATION"
        if d in oos_dates:
            return "OOS"
        return "WARMUP"

    print(f"Loaded {len(stock_data)} stocks | Total sessions={len(all_dates)} | Eval={n_eval} (Train={len(train_dates)}, Val={len(val_dates)}, OOS={len(oos_dates)})")

    tfs = [5, 10]
    entry_modes = ["wick_only", "wick_1m_breakout", "wick_ohlcv_footprint", "wick_ohlcv_fp_delta_cvd"]
    exit_modes = ["fixed_1r", "fixed_2r", "opp_liq", "trailing_sl"]

    all_trades_csv: List[Dict[str, Any]] = []
    combo_raw: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    combo_port: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for tf in tfs:
        # Collect per-(day, entry_mode) signals across all stocks
        signals_by_day_em: Dict[Tuple[str, str], List[Tuple[int, str, str, float, float, Optional[float], List[Dict[str, Any]], str]]] = defaultdict(list)

        for sym, sessions, daily in stock_data:
            days = sorted(daily.keys())
            for idx in range(WARMUP_SESSIONS, len(days)):
                prev_d = days[idx - 1]
                cur_d = days[idx]
                if cur_d not in train_dates and cur_d not in val_dates and cur_d not in oos_dates:
                    continue
                ps = daily[prev_d]
                # Dynamic rolling stock selection (zero lookahead)
                if ps["cl"] <= 100.0 or ps["avg_vol"] < 800000 or not (1.5 <= ps["atr_pct"] <= 6.0) or ps["turnover"] < 5e7:
                    continue
                if abs(ps["prev_ret"]) > 7.0:
                    continue

                bars_1m = sessions.get(cur_d, [])
                if len(bars_1m) < 120:
                    continue
                gap_pct = abs((bars_1m[0]["o"] - ps["cl"]) / ps["cl"] * 100.0) if ps["cl"] > 0 else 0.0
                if gap_pct > 3.0:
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
                    cvd_slope = b["cvd"] - tf_bars[i - 3]["cvd"]

                    # Short setup at PDH
                    if b["h"] > pdh and b["c"] < pdh and upper_wick >= 0.45 * rng:
                        sl_px = b["h"] * 1.0005
                        opp = max(pdl, orl) if orl < b["l"] else pdl
                        fp_ok = vol_surge and (b["poc"] < (b["h"] - 0.30 * rng))
                        fp_delta_cvd_ok = fp_ok and (b["delta"] < 0) and (cvd_slope < 0)

                        bk_bar = None
                        for nb in bars_1m:
                            if b["min"] < nb["min"] <= b["min"] + 5 and nb["l"] < b["l"]:
                                bk_bar = nb
                                break

                        signals_by_day_em[(cur_d, "wick_only")].append((b["min"], sym, "SHORT", b["c"], sl_px, opp, bars_1m, b["hhmm"]))
                        if bk_bar is not None:
                            signals_by_day_em[(cur_d, "wick_1m_breakout")].append((bk_bar["min"], sym, "SHORT", b["l"], sl_px, opp, bars_1m, bk_bar["hhmm"]))
                        if fp_ok:
                            signals_by_day_em[(cur_d, "wick_ohlcv_footprint")].append((b["min"], sym, "SHORT", b["c"], sl_px, opp, bars_1m, b["hhmm"]))
                        if fp_delta_cvd_ok:
                            signals_by_day_em[(cur_d, "wick_ohlcv_fp_delta_cvd")].append((b["min"], sym, "SHORT", b["c"], sl_px, opp, bars_1m, b["hhmm"]))
                        break

                    # Long setup at PDL
                    elif b["l"] < pdl and b["c"] > pdl and lower_wick >= 0.45 * rng:
                        sl_px = b["l"] * 0.9995
                        opp = min(pdh, orh) if orh > b["h"] else pdh
                        fp_ok = vol_surge and (b["poc"] > (b["l"] + 0.30 * rng))
                        fp_delta_cvd_ok = fp_ok and (b["delta"] > 0) and (cvd_slope > 0)

                        bk_bar = None
                        for nb in bars_1m:
                            if b["min"] < nb["min"] <= b["min"] + 5 and nb["h"] > b["h"]:
                                bk_bar = nb
                                break

                        signals_by_day_em[(cur_d, "wick_only")].append((b["min"], sym, "LONG", b["c"], sl_px, opp, bars_1m, b["hhmm"]))
                        if bk_bar is not None:
                            signals_by_day_em[(cur_d, "wick_1m_breakout")].append((bk_bar["min"], sym, "LONG", b["h"], sl_px, opp, bars_1m, bk_bar["hhmm"]))
                        if fp_ok:
                            signals_by_day_em[(cur_d, "wick_ohlcv_footprint")].append((b["min"], sym, "LONG", b["c"], sl_px, opp, bars_1m, b["hhmm"]))
                        if fp_delta_cvd_ok:
                            signals_by_day_em[(cur_d, "wick_ohlcv_fp_delta_cvd")].append((b["min"], sym, "LONG", b["c"], sl_px, opp, bars_1m, b["hhmm"]))
                        break

        # Evaluate Raw (uncapped) and Portfolio (capped at 3/day)
        for em in entry_modes:
            day_keys = sorted(d for (d, e_m) in signals_by_day_em.keys() if e_m == em)
            for cur_d in day_keys:
                items = sorted(signals_by_day_em[(cur_d, em)], key=lambda x: (x[0], x[1]))
                split = get_split(cur_d)
                regime = regimes.get(cur_d, "SIDEWAYS")
                for rank_idx, (e_min, sym, side, e_px, sl_px, opp, b1m, e_hhmm) in enumerate(items):
                    in_port = rank_idx < MAX_TRADES_PER_DAY
                    for xm in exit_modes:
                        sim = simulate_trade(side, e_px, sl_px, e_min, b1m, xm, opp)
                        if sim is None:
                            continue
                        key = f"{tf}m|{em}|{xm}"
                        rec = {
                            "combo": key, "tf": f"{tf}m", "entry": em, "exit": xm,
                            "date": cur_d, "month": cur_d[:7], "split": split, "regime": regime,
                            "symbol": sym, "side": side, "entry_time": e_hhmm,
                            "entry_px": round(e_px, 2), "sl_px": round(sl_px, 2),
                            "exit_time": sim["exit_hhmm"], "exit_px": sim["exit_px"],
                            "reason": sim["reason"], "ambiguous": sim["ambiguous"],
                            "gross_r": sim["gross_r"], "net_r": sim["net_r"],
                            "in_portfolio": in_port,
                        }
                        combo_raw[key].append(rec)
                        if in_port:
                            combo_port[key].append(rec)
                        if tf == 5 and xm in ("fixed_2r", "opp_liq"):
                            all_trades_csv.append(rec)

    # Write CSV (5m fixed_2r & opp_liq across all 4 entry modes for inspection)
    if all_trades_csv:
        with open(CSV_OUT, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(all_trades_csv[0].keys()))
            writer.writeheader()
            writer.writerows(all_trades_csv)

    # Summarize all combos across TRAIN, VALIDATION, OOS
    summary_rows = []
    for key in sorted(combo_raw.keys()):
        tf_s, em, xm = key.split("|")
        row = {"combo": key, "tf": tf_s, "entry": em, "exit": xm, "raw": {}, "portfolio": {}}
        for sp in ("TRAIN", "VALIDATION", "OOS"):
            row["raw"][sp] = compute_metrics([t for t in combo_raw[key] if t["split"] == sp])
            row["portfolio"][sp] = compute_metrics([t for t in combo_port[key] if t["split"] == sp])
        summary_rows.append(row)

    # Freeze best combo from VALIDATION (raw & portfolio)
    best_val_raw = max(summary_rows, key=lambda r: (r["raw"]["VALIDATION"]["exp_r"] if r["raw"]["VALIDATION"]["trades"] >= 20 else -99))
    best_val_port = max(summary_rows, key=lambda r: (r["portfolio"]["VALIDATION"]["exp_r"] if r["portfolio"]["VALIDATION"]["trades"] >= 10 else -99))

    # Monthly & Regime breakdown for best_val_raw
    frozen_key = best_val_raw["combo"]
    frozen_trades = combo_raw[frozen_key]
    monthly = {}
    for m in sorted({t["month"] for t in frozen_trades}):
        monthly[m] = compute_metrics([t for t in frozen_trades if t["month"] == m])
    by_regime = {}
    for sp in ("TRAIN", "VALIDATION", "OOS"):
        by_regime[sp] = {}
        for rg in ("BULL", "BEAR", "SIDEWAYS"):
            by_regime[sp][rg] = compute_metrics([t for t in frozen_trades if t["split"] == sp and t["regime"] == rg])

    report = {
        "data_audit": {
            "stocks_loaded": len(stock_data),
            "total_sessions": len(all_dates),
            "warmup_sessions": WARMUP_SESSIONS,
            "train_dates": sorted(train_dates),
            "val_dates": sorted(val_dates),
            "oos_dates": sorted(oos_dates),
            "footprint_data_type": "OHLCV_ESTIMATED_NOT_GENUINE_BID_ASK",
            "friction_rt_pct": TOTAL_FRICTION_RT * 100.0,
        },
        "frozen_selection_from_validation": {
            "raw_best_combo": best_val_raw["combo"],
            "portfolio_best_combo": best_val_port["combo"],
        },
        "frozen_monthly": monthly,
        "frozen_by_regime": by_regime,
        "all_combos": summary_rows,
    }
    with open(JSON_OUT, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print("\n=== RAW SIGNAL (UNCAPPED) — TRAIN / VALIDATION / OOS ===")
    for sp in ("TRAIN", "VALIDATION", "OOS"):
        print(f"\n--- {sp} (Top 8 by E(R)) ---")
        top = sorted(summary_rows, key=lambda r: r["raw"][sp]["exp_r"], reverse=True)[:8]
        for r in top:
            m = r["raw"][sp]
            print(f"{r['combo']:<36} N={m['trades']:>4} WR={m['win_rate']:>5.1f}% [{m['wilson_ci'][0]:.1f}-{m['wilson_ci'][1]:.1f}] PF={m['pf']:>4.2f} E(R)={m['exp_r']:+.3f} DD={m['max_dd_r']:>5.1f}R Net={m['net_return_pct']:>+6.1f}%")

    print(f"\nFROZEN VALIDATION WINNER (RAW): {best_val_raw['combo']}")
    print("  TRAIN     :", best_val_raw["raw"]["TRAIN"])
    print("  VALIDATION:", best_val_raw["raw"]["VALIDATION"])
    print("  OOS       :", best_val_raw["raw"]["OOS"])
    print(f"\nFROZEN VALIDATION WINNER (PORTFOLIO 3/DAY): {best_val_port['combo']}")
    print("  TRAIN     :", best_val_port["portfolio"]["TRAIN"])
    print("  VALIDATION:", best_val_port["portfolio"]["VALIDATION"])
    print("  OOS       :", best_val_port["portfolio"]["OOS"])


if __name__ == "__main__":
    main()
