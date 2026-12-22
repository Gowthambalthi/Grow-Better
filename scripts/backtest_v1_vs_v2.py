"""
Head-to-Head Backtest: Liquidity Sweep V1 vs Liquidity Sweep V2
Uses 1-minute NSE corpus (data/ohlcv_1m_90d/, 65 sessions, 81 stocks):
  - V1: 15m PDH Sweep Short (09:30-11:30, wick >= 70%, 15m val >= 1 Cr, SL = h + 0.5*ATR14, 2.0R, 15:00 EOD)
  - V2: 15m PDH Short & PDL Long (09:30-14:30, wick >= 50%, 15m val >= 50L, RVOL >= 1.5x,
        1m Delta aligned, SL = extreme +/- 0.05%, 2.0R, 15:15 EOD, max 3/day)
Splits: 15 warmup + 20 Train + 15 Validation + 15 Untouched OOS.
Friction: 0.10% RT NSE intraday cost.
"""
import json
import math
import os
import statistics
from collections import defaultdict
from typing import Any, Dict, List, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data", "ohlcv_1m_90d")
OUT_PATH = os.path.join(BASE_DIR, "data", "backtest_v1_vs_v2.json")

FRICTION_RT = 0.0010
RISK_PER_TRADE = 0.005
WARMUP = 15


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


def parse_sessions(candles: List[List[Any]]) -> Dict[str, List[Dict[str, Any]]]:
    sessions: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    prev_c = None
    cur_day = None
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
        if prev_c is not None and c > prev_c:
            delta = v
        elif prev_c is not None and c < prev_c:
            delta = -v
        elif c >= o:
            delta = v
        else:
            delta = -v
        prev_c = c
        sessions[day].append({
            "hhmm": hhmm,
            "min": int(hhmm[:2]) * 60 + int(hhmm[3:5]),
            "o": o, "h": h, "l": l, "c": c, "v": v, "delta": delta,
        })
    return dict(sessions)


def agg_15m(bars_1m: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    buckets: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for b in bars_1m:
        bidx = (b["min"] - (9 * 60 + 15)) // 15
        if bidx >= 0:
            buckets[bidx].append(b)
    out = []
    for k in sorted(buckets.keys()):
        sub = buckets[k]
        out.append({
            "hhmm": sub[-1]["hhmm"],
            "min": sub[-1]["min"],
            "o": sub[0]["o"],
            "h": max(x["h"] for x in sub),
            "l": min(x["l"] for x in sub),
            "c": sub[-1]["c"],
            "v": sum(x["v"] for x in sub),
            "delta": sum(x["delta"] for x in sub),
        })
    return out


def sim_1m(side: str, ep: float, sl: float, tgt: float, entry_min: int, bars_1m: List[Dict[str, Any]], eod_min: int) -> float:
    risk = abs(ep - sl)
    exit_px = None
    for b in bars_1m:
        if b["min"] <= entry_min:
            continue
        if b["min"] >= eod_min:
            exit_px = b["c"]
            break
        if side == "SHORT":
            if b["h"] >= sl:
                exit_px = sl
                break
            if b["l"] <= tgt:
                exit_px = tgt
                break
        else:
            if b["l"] <= sl:
                exit_px = sl
                break
            if b["h"] >= tgt:
                exit_px = tgt
                break
    if exit_px is None:
        rem = [b for b in bars_1m if b["min"] > entry_min]
        exit_px = rem[-1]["c"] if rem else ep
    gross = (ep - exit_px) if side == "SHORT" else (exit_px - ep)
    return (gross - ep * FRICTION_RT) / risk


def metrics(rs: List[float]) -> Dict[str, Any]:
    n = len(rs)
    if n == 0:
        return {"trades": 0, "win_rate": 0.0, "wilson_ci": [0.0, 0.0], "pf": 0.0, "exp_r": 0.0, "exp_ci": [0.0, 0.0], "max_dd_r": 0.0, "net_pct": 0.0}
    wins = sum(1 for r in rs if r > 0)
    wr = wins / n * 100.0
    w_lo, w_hi = wilson_ci(wins, n)
    er, er_lo, er_hi = mean_ci(rs)
    gp = sum(r for r in rs if r > 0)
    gl = abs(sum(r for r in rs if r < 0))
    pf = (gp / gl) if gl > 0 else 99.0
    eq = peak = dd_max = 0.0
    for r in rs:
        eq += r
        peak = max(peak, eq)
        dd_max = max(dd_max, peak - eq)
    return {
        "trades": n,
        "win_rate": round(wr, 2),
        "wilson_ci": [round(w_lo, 2), round(w_hi, 2)],
        "pf": round(pf, 2),
        "exp_r": round(er, 4),
        "exp_ci": [round(er_lo, 4), round(er_hi, 4)],
        "max_dd_r": round(dd_max, 2),
        "net_pct": round(sum(rs) * RISK_PER_TRADE * 100.0, 2),
    }


def main():
    files = sorted(f for f in os.listdir(DATA_DIR) if f.endswith(".json") and not f.startswith("_"))
    all_dates_set = set()
    stocks = []
    for fn in files:
        sym = fn[:-5].upper()
        raw = json.load(open(os.path.join(DATA_DIR, fn), encoding="utf-8"))
        c = raw.get("candles") or []
        if len(c) < 3000:
            continue
        sess = parse_sessions(c)
        days = sorted(d for d, b in sess.items() if len(b) >= 100)
        if len(days) < WARMUP + 10:
            continue
        stocks.append((sym, sess, days))
        all_dates_set.update(days)

    all_dates = sorted(all_dates_set)
    eval_dates = all_dates[WARMUP:]
    n_ev = len(eval_dates)
    t_end = int(n_ev * 0.40)
    v_end = int(n_ev * 0.70)
    splits = {
        "TRAIN": set(eval_dates[:t_end]),
        "VALIDATION": set(eval_dates[t_end:v_end]),
        "OOS": set(eval_dates[v_end:]),
    }

    v1_trades: List[Tuple[str, float]] = []
    v2_pool_by_day: Dict[str, List[Tuple[int, str, float]]] = defaultdict(list)

    for sym, sess, days in stocks:
        # Build rolling 15m ATR14 & vol20 across days
        all_15m = []
        day_15m = {}
        for d in days:
            b15 = agg_15m(sess[d])
            day_15m[d] = b15
            for b in b15:
                all_15m.append((d, b))

        trs, vols = [], []
        prev_c = None
        enriched_day = defaultdict(list)
        for d, b in all_15m:
            tr = max(b["h"] - b["l"], abs(b["h"] - prev_c) if prev_c else 0.0, abs(b["l"] - prev_c) if prev_c else 0.0)
            trs.append(tr)
            vols.append(b["v"])
            atr14 = sum(trs[-14:]) / len(trs[-14:])
            vol20 = sum(vols[-20:]) / len(vols[-20:])
            b_en = dict(b, atr14=atr14, vol20=vol20)
            enriched_day[d].append(b_en)
            prev_c = b["c"]

        for i in range(WARMUP, len(days)):
            prev_d, cur_d = days[i - 1], days[i]
            b1m = sess[cur_d]
            pdh = max(x["h"] for x in sess[prev_d])
            pdl = min(x["l"] for x in sess[prev_d])
            bars_cur = enriched_day[cur_d]

            # V1: 09:30-11:30, PDH sweep short, hi_wick >= 70%, 15m turnover >= 1 Cr, RVOL >= 1.5
            for b in bars_cur:
                if not ("09:30" <= b["hhmm"] <= "11:30"):
                    continue
                rng = b["h"] - b["l"]
                vr = b["v"] / max(b["vol20"], 1.0)
                if b["atr14"] <= 0 or vr < 1.5 or rng <= 0 or (b["c"] * b["v"]) < 10_000_000:
                    continue
                hi_wick = (b["h"] - max(b["o"], b["c"])) / rng
                if b["h"] > pdh and b["c"] < pdh and hi_wick >= 0.70:
                    ep = b["c"]
                    sl = b["h"] + 0.5 * b["atr14"]
                    rp = (sl - ep) / ep
                    if 0.003 <= rp <= 0.025:
                        tgt = ep - 2.0 * (sl - ep)
                        r_val = sim_1m("SHORT", ep, sl, tgt, b["min"], b1m, 15 * 60)
                        v1_trades.append((cur_d, r_val))
                    break

            # V2: 09:30-14:30, PDH Short / PDL Long, wick >= 50%, 15m turnover >= 50L, RVOL >= 1.5, Delta aligned
            for b in bars_cur:
                if not ("09:30" <= b["hhmm"] <= "14:30"):
                    continue
                rng = b["h"] - b["l"]
                vr = b["v"] / max(b["vol20"], 1.0)
                if b["atr14"] <= 0 or vr < 1.5 or rng <= 0 or (b["c"] * b["v"]) < 5_000_000:
                    continue
                hi_wick = (b["h"] - max(b["o"], b["c"])) / rng
                lo_wick = (min(b["o"], b["c"]) - b["l"]) / rng
                is_s = b["h"] > pdh and b["c"] < pdh and hi_wick >= 0.50 and b["delta"] < 0
                is_l = b["l"] < pdl and b["c"] > pdl and lo_wick >= 0.50 and b["delta"] > 0
                if is_s or is_l:
                    side = "SHORT" if is_s else "LONG"
                    ep = b["c"]
                    sl = (b["h"] * 1.0005) if side == "SHORT" else (b["l"] * 0.9995)
                    rp = abs(sl - ep) / ep
                    if 0.002 <= rp <= 0.025:
                        tgt = (ep - 2.0 * abs(sl - ep)) if side == "SHORT" else (ep + 2.0 * abs(sl - ep))
                        r_val = sim_1m(side, ep, sl, tgt, b["min"], b1m, 15 * 60 + 15)
                        v2_pool_by_day[cur_d].append((b["min"], sym, r_val))
                    break

    v2_raw_trades = [(d, r) for d, items in v2_pool_by_day.items() for (_, _, r) in items]
    v2_port_trades = []
    for d, items in v2_pool_by_day.items():
        items.sort(key=lambda x: (x[0], x[1]))
        for _, _, r in items[:3]:
            v2_port_trades.append((d, r))

    out = {"V1": {}, "V2_RAW": {}, "V2_PORTFOLIO_3_DAY": {}}
    for name, tr_list in (("V1", v1_trades), ("V2_RAW", v2_raw_trades), ("V2_PORTFOLIO_3_DAY", v2_port_trades)):
        for sp, dset in splits.items():
            out[name][sp] = metrics([r for d, r in tr_list if d in dset])
        out[name]["ALL"] = metrics([r for _, r in tr_list])

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)

    print(f"Stocks={len(stocks)} | Sessions={len(all_dates)} (Eval={n_ev})")
    for name in ("V1", "V2_RAW", "V2_PORTFOLIO_3_DAY"):
        print(f"\n=== {name} ===")
        for sp in ("TRAIN", "VALIDATION", "OOS", "ALL"):
            m = out[name][sp]
            print(f"  {sp:<10} N={m['trades']:>3} WR={m['win_rate']:>5.1f}% [{m['wilson_ci'][0]:.1f}-{m['wilson_ci'][1]:.1f}] PF={m['pf']:>4.2f} E(R)={m['exp_r']:+.3f} DD={m['max_dd_r']:>5.1f}R Net={m['net_pct']:>+6.2f}%")


if __name__ == "__main__":
    main()
