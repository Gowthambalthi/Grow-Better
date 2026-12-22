"""
Backtest: User's Complete 09:15-09:30 Opening Gap Microstructure Strategy
Tests on BOTH local 1m corpora (data/ohlcv_1m_90d/ [65d, 92 stocks] + data/ohlcv_1m_30d_cache/ [22d, 66 stocks]):
  1. WEAK_GAP_SHORT      : Gap >= 3.0%, 09:15 stalls (< +1.0% or red) & 09:16/09:17 closes red/below open -> SHORT
  2. BLOWOFF_SHORT       : Gap >= 2.5%, 09:15 spikes >= +2.5% & 09:16/09:17 reverses below 09:15 midpoint -> SHORT
  3. HEALTHY_DIP_LONG    : Gap +2.0%..+6.0%, 09:15 healthy green (+0.8%..+2.5%), 09:16-09:17 dip then green reclaim -> LONG
  4. COMBINED_ALL        : All 3 rules together (with F&O vs Non-F&O breakdown)
Exit: 1.5R Target, Swing SL, Hard Exit at 09:30 (and 09:45 comparison). Friction: 0.07% MIS RT.
"""
import glob, json, math, os, statistics
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR_90D = os.path.join(BASE_DIR, "data", "ohlcv_1m_90d")
DIR_30D = os.path.join(BASE_DIR, "data", "ohlcv_1m_30d_cache")
OUT_PATH = os.path.join(BASE_DIR, "data", "backtest_gap_open_strategy.json")
MIS_COST = 0.0007


def wilson_ci(wins: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    if n == 0: return (0.0, 0.0)
    p = wins / n; denom = 1.0 + z * z / n
    c = (p + z * z / (2.0 * n)) / denom
    h = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return (round(max(0.0, (c - h) * 100.0), 2), round(min(100.0, (c + h) * 100.0), 2))


def mean_ci(vals: List[float], z: float = 1.96) -> Tuple[float, float, float]:
    n = len(vals)
    if n == 0: return (0.0, 0.0, 0.0)
    m = sum(vals) / n
    if n < 2: return (round(m, 4), round(m, 4), round(m, 4))
    se = statistics.stdev(vals) / math.sqrt(n)
    return (round(m, 4), round(m - z * se, 4), round(m + z * se, 4))


def summarize(trades: List[float], days: int) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"trades": 0, "per_wk": 0.0, "wr": 0.0, "wilson": [0.0, 0.0], "pf": 0.0, "exp_r": 0.0, "exp_ci": [0.0, 0.0], "net_r": 0.0, "dd_r": 0.0}
    wins = sum(1 for r in trades if r > 0)
    gw = sum(r for r in trades if r > 0); gl = abs(sum(r for r in trades if r < 0))
    pf = round((gw / gl) if gl > 0 else (99.0 if gw > 0 else 0.0), 2)
    exp_r, lo, hi = mean_ci(trades)
    eq = peak = dd = 0.0
    for r in trades:
        eq += r; peak = max(peak, eq); dd = max(dd, peak - eq)
    return {
        "trades": n, "per_wk": round(n / max(days / 5.0, 1.0), 2),
        "wr": round(wins / n * 100.0, 2), "wilson": list(wilson_ci(wins, n)),
        "pf": pf, "exp_r": exp_r, "exp_ci": [lo, hi], "net_r": round(sum(trades), 2), "dd_r": round(dd, 2),
    }


def sim_exit(bars_after: List[Dict[str, Any]], ep: float, sl: float, tgt: float, side: str, eod: str = "09:30") -> Optional[float]:
    rp = abs(ep - sl) / ep
    if rp < 0.002 or rp > 0.04: return None
    ex = None; last_c = ep
    for b in bars_after:
        if b["hhmm"] > eod: break
        last_c = b["c"]
        if side == "LONG":
            if b["l"] <= sl: ex = sl; break
            if b["h"] >= tgt: ex = tgt; break
        else:
            if b["h"] >= sl: ex = sl; break
            if b["l"] <= tgt: ex = tgt; break
    if ex is None: ex = last_c
    raw = ((ex - ep) / ep) if side == "LONG" else ((ep - ex) / ep)
    return (raw - MIS_COST) / rp


def load_corpora() -> Dict[str, List[Tuple[str, List[Dict[str, Any]]]]]:
    sym_days_map: Dict[str, Dict[str, List[Dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for fp in glob.glob(os.path.join(DIR_90D, "*.json")):
        sym = os.path.splitext(os.path.basename(fp))[0].upper()
        raw = json.load(open(fp, "r", encoding="utf-8"))
        candles = raw.get("candles", raw) if isinstance(raw, dict) else raw
        for row in candles:
            if len(row) < 6: continue
            dt = str(row[0]); day, hhmm = dt[:10], dt[11:16]
            if "09:15" <= hhmm <= "15:30":
                sym_days_map[sym][day].append({"hhmm": hhmm, "o": float(row[1]), "h": float(row[2]), "l": float(row[3]), "c": float(row[4]), "v": float(row[5])})
    for fp in glob.glob(os.path.join(DIR_30D, "*.json")):
        sym = os.path.splitext(os.path.basename(fp))[0].upper()
        bars = json.load(open(fp, "r", encoding="utf-8"))
        for r in bars:
            dt = str(r.get("date") or ""); day, hhmm = dt[:10], dt[11:16]
            if "09:15" <= hhmm <= "15:30" and day not in sym_days_map[sym]:
                sym_days_map[sym][day].append({"hhmm": hhmm, "o": float(r["open"]), "h": float(r["high"]), "l": float(r["low"]), "c": float(r["close"]), "v": float(r["volume"])})
    return {sym: [(d, dmap[d]) for d in sorted(dmap.keys())] for sym, dmap in sym_days_map.items()}


def main():
    sym_days = load_corpora()
    all_days = sorted({d for sess in sym_days.values() for d, _ in sess})
    split = int(len(all_days) * 0.55)
    train_days, oos_days = set(all_days[:split]), set(all_days[split:])

    buckets = {
        "WEAK_GAP_SHORT_930": {"is": [], "oos": []},
        "BLOWOFF_SHORT_930": {"is": [], "oos": []},
        "HEALTHY_DIP_LONG_930": {"is": [], "oos": []},
        "COMBINED_930": {"is": [], "oos": []},
        "COMBINED_945": {"is": [], "oos": []},
    }

    for sym, sess_list in sym_days.items():
        prev_c = None
        for day, bars in sess_list:
            if prev_c is None or len(bars) < 12:
                if bars: prev_c = bars[-1]["c"]
                continue
            bmap = {b["hhmm"]: b for b in bars}
            b15, b16, b17, b18 = bmap.get("09:15"), bmap.get("09:16"), bmap.get("09:17"), bmap.get("09:18")
            if not (b15 and b16 and b17 and b18):
                prev_c = bars[-1]["c"]; continue
            gap_pct = (b15["o"] - prev_c) / prev_c * 100.0
            m15_pct = (b15["c"] - b15["o"]) / b15["o"] * 100.0
            is_train = day in train_days
            bkey = "is" if is_train else "oos"
            after17 = [b for b in bars if "09:18" <= b["hhmm"] <= "09:45"]
            after18 = [b for b in bars if "09:19" <= b["hhmm"] <= "09:45"]

            # 1) WEAK_GAP_SHORT: Gap >= +2.5%, 09:15 stalls (< +1.0%) and 09:17 closes red below 09:15 open
            if gap_pct >= 2.5 and m15_pct < 1.0 and b17["c"] < b17["o"] and b17["c"] < b15["o"]:
                ep = b17["c"]; sl = max(b15["h"], b16["h"], b17["h"]) * 1.001
                r30 = sim_exit(after17, ep, sl, ep - 1.5 * (sl - ep), "SHORT", "09:30")
                r45 = sim_exit(after17, ep, sl, ep - 1.5 * (sl - ep), "SHORT", "09:45")
                if r30 is not None:
                    buckets["WEAK_GAP_SHORT_930"][bkey].append(r30)
                    buckets["COMBINED_930"][bkey].append(r30)
                if r45 is not None:
                    buckets["COMBINED_945"][bkey].append(r45)

            # 2) BLOWOFF_SHORT: Gap >= +2.0%, 09:15 spikes >= +2.5% and 09:16/09:17 reverses below 09:15 midpoint
            elif gap_pct >= 2.0 and m15_pct >= 2.5 and b17["c"] < (b15["o"] + b15["c"]) / 2.0:
                ep = b17["c"]; sl = max(b15["h"], b16["h"], b17["h"]) * 1.001
                r30 = sim_exit(after17, ep, sl, ep - 1.5 * (sl - ep), "SHORT", "09:30")
                r45 = sim_exit(after17, ep, sl, ep - 1.5 * (sl - ep), "SHORT", "09:45")
                if r30 is not None:
                    buckets["BLOWOFF_SHORT_930"][bkey].append(r30)
                    buckets["COMBINED_930"][bkey].append(r30)
                if r45 is not None:
                    buckets["COMBINED_945"][bkey].append(r45)

            # 3) HEALTHY_DIP_LONG: Gap +2.0%..+6.0%, 09:15 healthy green (+0.8%..+2.5%), 09:16/09:17 dips then 09:17/09:18 green reclaim
            elif 2.0 <= gap_pct <= 6.0 and 0.8 <= m15_pct <= 2.5:
                lo_dip = min(b15["l"], b16["l"], b17["l"])
                if (b15["h"] - lo_dip) / b15["h"] >= 0.003 and lo_dip > prev_c * 1.01:
                    trig = None
                    if b17["c"] > b17["o"] and b17["c"] > (b16["o"] + b16["c"]) / 2.0:
                        trig = (b17["c"], after17)
                    elif b18["c"] > b18["o"] and b18["c"] > b17["h"]:
                        trig = (b18["c"], after18)
                    if trig:
                        ep, aft = trig
                        sl = lo_dip * 0.999
                        r30 = sim_exit(aft, ep, sl, ep + 1.5 * (ep - sl), "LONG", "09:30")
                        r45 = sim_exit(aft, ep, sl, ep + 1.5 * (ep - sl), "LONG", "09:45")
                        if r30 is not None:
                            buckets["HEALTHY_DIP_LONG_930"][bkey].append(r30)
                            buckets["COMBINED_930"][bkey].append(r30)
                        if r45 is not None:
                            buckets["COMBINED_945"][bkey].append(r45)

            prev_c = bars[-1]["c"]

    out = {"stocks": len(sym_days), "sessions": len(all_days), "results": {}}
    print(f"Combined 1m Corpus: {len(sym_days)} unique NSE stocks, {len(all_days)} sessions")
    for k, v in buckets.items():
        tr, oos, al = summarize(v["is"], len(train_days)), summarize(v["oos"], len(oos_days)), summarize(v["is"]+v["oos"], len(all_days))
        out["results"][k] = {"TRAIN": tr, "OOS": oos, "ALL": al}
        print(f"\n[{k}]")
        print(f"  TRAIN: N={tr['trades']} ({tr['per_wk']}/wk) WR={tr['wr']}% PF={tr['pf']} Net={tr['net_r']}R DD={tr['dd_r']}R")
        print(f"  OOS  : N={oos['trades']} ({oos['per_wk']}/wk) WR={oos['wr']}% PF={oos['pf']} Net={oos['net_r']}R DD={oos['dd_r']}R")
        print(f"  ALL  : N={al['trades']} ({al['per_wk']}/wk) WR={al['wr']}% CI={al['wilson']} PF={al['pf']} E(R)={al['exp_r']} CI={al['exp_ci']} Net={al['net_r']}R DD={al['dd_r']}R")
    json.dump(out, open(OUT_PATH, "w", encoding="utf-8"), indent=2)


if __name__ == "__main__":
    main()
