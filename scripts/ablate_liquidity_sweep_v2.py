"""
Ablation Study for Liquidity Sweep V1 -> V2
Tests common YouTube / institutional Liquidity Sweep claims one-by-one on our
91-stock x 65-session 1-minute NSE corpus (15 warmup + 20 Train + 15 Val + 15 OOS)
with 0.10% RT NSE intraday friction:
  H0: V1 Baseline (15m PDH Short + PDL Long, 09:30-11:30, wick>=70%, RVOL>=1.5x, val>=1Cr, SL=ext+/-0.5*ATR, 2.0R)
  H1: Open Inside Prior Range (PDL <= open <= PDH — skip gap-throughs)
  H2: NIFTY Trend Alignment (Short only if NIFTY day ret <= +0.25%; Long only if >= -0.25%)
  H3: Tighter Killzone (09:30-10:45 IST morning sweep only)
  H4: Liquid Mid/Large Cap + Moderate ATR% (turnover >= 25Cr, 1.5% <= ATR% <= 4.5%)
  H5: Combined (H1 + H2 + H4, wick >= 60%, RVOL >= 1.8x)
  H6: Combined + 1:1.5 RR (vs 2.0R)
"""
import json
import math
import os
import statistics
from collections import defaultdict
from typing import Any, Dict, List, Set, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data", "ohlcv_1m_90d")
NIFTY_PATH = os.path.join(DATA_DIR, "_NIFTY_DAILY.json")
UNIV_PATH = os.path.join(BASE_DIR, "data", "universe_filtered.json")
OUT_PATH = os.path.join(BASE_DIR, "data", "ablate_liquidity_sweep_v2.json")

FRICTION_RT = 0.0010
WARMUP = 15


def wilson_ci(wins: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = wins / n
    d = 1.0 + z * z / n
    c = (p + z * z / (2.0 * n)) / d
    h = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / d
    return (max(0.0, (c - h) * 100.0), min(100.0, (c + h) * 100.0))


def metrics(rs: List[float]) -> Dict[str, Any]:
    n = len(rs)
    if n == 0:
        return {"n": 0, "wr": 0.0, "ci": [0.0, 0.0], "pf": 0.0, "er": 0.0, "dd": 0.0, "net_r": 0.0}
    w = sum(1 for r in rs if r > 0)
    wr = w / n * 100.0
    lo, hi = wilson_ci(w, n)
    er = sum(rs) / n
    gp = sum(r for r in rs if r > 0)
    gl = abs(sum(r for r in rs if r < 0))
    pf = (gp / gl) if gl > 0 else 99.0
    eq = pk = dd = 0.0
    for r in rs:
        eq += r
        pk = max(pk, eq)
        dd = max(dd, pk - eq)
    return {"n": n, "wr": round(wr, 1), "ci": [round(lo, 1), round(hi, 1)], "pf": round(pf, 2), "er": round(er, 3), "dd": round(dd, 1), "net_r": round(sum(rs), 2)}


def load_nifty_daily_ret() -> Dict[str, float]:
    if not os.path.exists(NIFTY_PATH):
        return {}
    bars = sorted(json.load(open(NIFTY_PATH, encoding="utf-8")), key=lambda x: x["date"])
    out = {}
    for i in range(1, len(bars)):
        pc = float(bars[i - 1]["close"])
        c = float(bars[i]["close"])
        if pc > 0:
            out[bars[i]["date"]] = (c - pc) / pc * 100.0
    return out


def parse_sessions(candles: List[List[Any]]) -> Dict[str, List[Dict[str, Any]]]:
    sess = defaultdict(list)
    for row in candles:
        if len(row) < 6:
            continue
        dt, o, h, l, c, v = str(row[0]), float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5])
        hhmm = dt[11:16]
        if hhmm < "09:15" or hhmm > "15:30":
            continue
        sess[dt[:10]].append({"hhmm": hhmm, "min": int(hhmm[:2]) * 60 + int(hhmm[3:5]), "o": o, "h": h, "l": l, "c": c, "v": v})
    return dict(sess)


def agg_15m(bars_1m: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    buckets = defaultdict(list)
    for b in bars_1m:
        k = (b["min"] - 555) // 15
        if k >= 0:
            buckets[k].append(b)
    out = []
    for k in sorted(buckets.keys()):
        sub = buckets[k]
        out.append({
            "hhmm": sub[-1]["hhmm"], "min": sub[-1]["min"],
            "o": sub[0]["o"], "h": max(x["h"] for x in sub), "l": min(x["l"] for x in sub),
            "c": sub[-1]["c"], "v": sum(x["v"] for x in sub),
        })
    return out


def sim_1m(side: str, ep: float, sl: float, tgt: float, entry_min: int, bars_1m: List[Dict[str, Any]], eod_min: int = 900) -> float:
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


def main():
    univ = {s["symbol"]: s for s in json.load(open(UNIV_PATH, encoding="utf-8")).get("stocks", [])}
    nifty_ret = load_nifty_daily_ret()
    files = sorted(f for f in os.listdir(DATA_DIR) if f.endswith(".json") and not f.startswith("_"))

    stocks = []
    all_dates_set: Set[str] = set()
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
        "VAL": set(eval_dates[t_end:v_end]),
        "OOS": set(eval_dates[v_end:]),
    }

    hyps = ["H0_V1_BASE", "H1_OPEN_INSIDE", "H2_NIFTY_ALIGN", "H3_MORNING_1045", "H4_LIQ_ATR_CAP", "H5_COMBO_2R", "H6_COMBO_1_5R"]
    trades: Dict[str, List[Tuple[str, float]]] = {h: [] for h in hyps}

    for sym, sess, days in stocks:
        u_info = univ.get(sym, {})
        liq_ok = (u_info.get("avgVol20", 0) >= 500000 and u_info.get("avgTurnoverCr", 0) >= 25.0)
        all_15m = []
        for d in days:
            for b in agg_15m(sess[d]):
                all_15m.append((d, b))
        trs, vols = [], []
        prev_c = None
        enriched = defaultdict(list)
        for d, b in all_15m:
            tr = max(b["h"] - b["l"], abs(b["h"] - prev_c) if prev_c else 0.0, abs(b["l"] - prev_c) if prev_c else 0.0)
            trs.append(tr)
            vols.append(b["v"])
            enriched[d].append(dict(b, atr14=sum(trs[-14:]) / len(trs[-14:]), vol20=sum(vols[-20:]) / len(vols[-20:])))
            prev_c = b["c"]

        # Daily ATR% from prior sessions
        d_trs = []
        d_prev_c = None
        d_atr_pct = {}
        for d in days:
            hi = max(x["h"] for x in sess[d])
            lo = min(x["l"] for x in sess[d])
            cl = sess[d][-1]["c"]
            tr = max(hi - lo, abs(hi - d_prev_c) if d_prev_c else 0.0, abs(lo - d_prev_c) if d_prev_c else 0.0)
            d_trs.append(tr)
            d_atr_pct[d] = (sum(d_trs[-14:]) / len(d_trs[-14:]) / cl * 100.0) if cl > 0 else 0.0
            d_prev_c = cl

        for i in range(WARMUP, len(days)):
            prev_d, cur_d = days[i - 1], days[i]
            if cur_d not in splits["TRAIN"] and cur_d not in splits["VAL"] and cur_d not in splits["OOS"]:
                continue
            b1m = sess[cur_d]
            pdh = max(x["h"] for x in sess[prev_d])
            pdl = min(x["l"] for x in sess[prev_d])
            day_open = b1m[0]["o"]
            open_inside = (pdl <= day_open <= pdh)
            n_ret = nifty_ret.get(cur_d, 0.0)
            atr_ok = (1.5 <= d_atr_pct.get(prev_d, 0.0) <= 4.5)

            for hname in hyps:
                end_hhmm = "10:45" if hname == "H3_MORNING_1045" else "11:30"
                min_wick = 0.60 if hname in ("H5_COMBO_2R", "H6_COMBO_1_5R") else 0.70
                min_rvol = 1.8 if hname in ("H5_COMBO_2R", "H6_COMBO_1_5R") else 1.5
                rr = 1.5 if hname == "H6_COMBO_1_5R" else 2.0

                if hname == "H1_OPEN_INSIDE" and not open_inside:
                    continue
                if hname in ("H4_LIQ_ATR_CAP", "H5_COMBO_2R", "H6_COMBO_1_5R") and (not liq_ok or not atr_ok):
                    continue
                if hname in ("H5_COMBO_2R", "H6_COMBO_1_5R") and not open_inside:
                    continue

                for b in enriched[cur_d]:
                    if not ("09:30" <= b["hhmm"] <= end_hhmm):
                        continue
                    rng = b["h"] - b["l"]
                    vr = b["v"] / max(b["vol20"], 1.0)
                    if b["atr14"] <= 0 or vr < min_rvol or rng <= 0 or (b["c"] * b["v"]) < 10_000_000:
                        continue
                    hi_w = (b["h"] - max(b["o"], b["c"])) / rng
                    lo_w = (min(b["o"], b["c"]) - b["l"]) / rng
                    is_s = b["h"] > pdh and b["c"] < pdh and hi_w >= min_wick
                    is_l = b["l"] < pdl and b["c"] > pdl and lo_w >= min_wick
                    if not (is_s or is_l):
                        continue
                    side = "SHORT" if is_s else "LONG"
                    if hname in ("H2_NIFTY_ALIGN", "H5_COMBO_2R", "H6_COMBO_1_5R"):
                        if side == "SHORT" and n_ret > 0.25:
                            continue
                        if side == "LONG" and n_ret < -0.25:
                            continue
                    ep = b["c"]
                    sl = (b["h"] + 0.5 * b["atr14"]) if side == "SHORT" else (b["l"] - 0.5 * b["atr14"])
                    rp = abs(sl - ep) / ep
                    if 0.003 <= rp <= 0.025:
                        tgt = (ep - rr * abs(sl - ep)) if side == "SHORT" else (ep + rr * abs(sl - ep))
                        trades[hname].append((cur_d, sim_1m(side, ep, sl, tgt, b["min"], b1m, 900)))
                    break

    report = {}
    print(f"Stocks={len(stocks)} | Sessions={len(all_dates)} (Train={len(splits['TRAIN'])}, Val={len(splits['VAL'])}, OOS={len(splits['OOS'])})\n")
    print(f"{'Hypothesis':<18} | {'TRAIN (N, WR, PF, E[R])':<28} | {'VAL (N, WR, PF, E[R])':<28} | {'OOS (N, WR, PF, E[R], NetR)':<32}")
    print("-" * 115)
    for h in hyps:
        row = {}
        parts = []
        for sp in ("TRAIN", "VAL", "OOS"):
            m = metrics([r for d, r in trades[h] if d in splits[sp]])
            row[sp] = m
            if sp == "OOS":
                parts.append(f"N={m['n']:>2} WR={m['wr']:>4.1f}% PF={m['pf']:>4.2f} E={m['er']:+.3f} ({m['net_r']:+.1f}R)")
            else:
                parts.append(f"N={m['n']:>2} WR={m['wr']:>4.1f}% PF={m['pf']:>4.2f} E={m['er']:+.3f}")
        report[h] = row
        print(f"{h:<18} | {parts[0]:<28} | {parts[1]:<28} | {parts[2]:<32}")
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)


if __name__ == "__main__":
    main()
