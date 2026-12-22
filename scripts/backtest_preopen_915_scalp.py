"""
Backtest: 09:15-09:30 Opening Gap + 1m Candle Space Scalping (Train vs OOS)
Corpus: data/ohlcv_1m_90d/*.json (92 NSE stocks, 1-minute bars)
Tests 4 exact 09:15-09:17 candle-space setups on gap movers (|gap| >= 1.5%):
  1. GAP_CONT_SHALLOW_PB : Gap >= 1.5%, 09:15-09:17 shallow pullback (<50%), enter 09:17 WITH gap
  2. GAP_CONT_FVG_SPACE  : Gap >= 1.5%, unfilled FVG space between 09:15 & 09:17, enter 09:17 WITH gap
  3. GAP_FADE_DEEP_PB    : Gap >= 2.0%, 09:15-09:17 fails (>60% pullback & reversal close), FADE gap
  4. RED_BAR_RECLAIM_917 : Gap >= 1.5%, 09:15/09:16 red profit-booking dip, 09:17/09:18 reclaims red high
Exit: 1.5R Target, Initial Swing SL, Hard Exit at 09:30 IST. Friction: 0.07% MIS RT.
"""
import glob
import json
import math
import os
import statistics
from collections import defaultdict
from typing import Any, Dict, List, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data", "ohlcv_1m_90d")
OUT_PATH = os.path.join(BASE_DIR, "data", "backtest_preopen_915_scalp.json")
MIS_COST = 0.0007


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


def summarize(trades: List[Dict[str, Any]], days: int) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"trades": 0, "per_wk": 0.0, "wr": 0.0, "wilson": [0.0, 0.0], "pf": 0.0, "exp_r": 0.0, "exp_ci": [0.0, 0.0], "net_r": 0.0, "dd_r": 0.0}
    rs = [t["r_mult"] for t in trades]
    wins = sum(1 for r in rs if r > 0)
    gw = sum(r for r in rs if r > 0)
    gl = abs(sum(r for r in rs if r < 0))
    pf = round((gw / gl) if gl > 0 else (99.0 if gw > 0 else 0.0), 2)
    exp_r, lo, hi = mean_ci(rs)
    eq = peak = dd = 0.0
    for r in rs:
        eq += r; peak = max(peak, eq); dd = max(dd, peak - eq)
    return {
        "trades": n,
        "per_wk": round(n / max(days / 5.0, 1.0), 2),
        "wr": round(wins / n * 100.0, 2),
        "wilson": list(wilson_ci(wins, n)),
        "pf": pf,
        "exp_r": exp_r,
        "exp_ci": [lo, hi],
        "net_r": round(sum(rs), 2),
        "dd_r": round(dd, 2),
    }


def sim_exit(bars_after: List[Dict[str, Any]], ep: float, sl: float, tgt: float, side: str) -> float:
    rp = abs(ep - sl) / ep
    if rp < 0.002 or rp > 0.03:
        return 0.0
    ex = None
    last_c = ep
    for b in bars_after:
        if b["hhmm"] > "09:30":
            break
        last_c = b["c"]
        if side == "LONG":
            if b["l"] <= sl: ex = sl; break
            if b["h"] >= tgt: ex = tgt; break
        else:
            if b["h"] >= sl: ex = sl; break
            if b["l"] <= tgt: ex = tgt; break
    if ex is None:
        ex = last_c
    raw = ((ex - ep) / ep) if side == "LONG" else ((ep - ex) / ep)
    return (raw - MIS_COST) / rp


def main():
    files = sorted(glob.glob(os.path.join(DATA_DIR, "*.json")))
    sym_days: Dict[str, List[Tuple[str, List[Dict[str, Any]]]]] = {}
    all_days_set = set()
    for fp in files:
        sym = os.path.splitext(os.path.basename(fp))[0]
        raw = json.load(open(fp, "r", encoding="utf-8"))
        candles = raw.get("candles", raw) if isinstance(raw, dict) else raw
        by_day = defaultdict(list)
        for row in candles:
            if len(row) < 6: continue
            dt = str(row[0]); day, hhmm = dt[:10], dt[11:16]
            if "09:15" <= hhmm <= "15:30":
                by_day[day].append({"hhmm": hhmm, "o": float(row[1]), "h": float(row[2]), "l": float(row[3]), "c": float(row[4]), "v": float(row[5])})
                all_days_set.add(day)
        if by_day:
            sym_days[sym] = [(d, by_day[d]) for d in sorted(by_day.keys())]

    all_days = sorted(all_days_set)
    split = int(len(all_days) * 0.55)
    train_days, oos_days = set(all_days[:split]), set(all_days[split:])

    setups = {k: {"is": [], "oos": []} for k in ["GAP_CONT_SHALLOW_PB", "GAP_CONT_FVG_SPACE", "GAP_FADE_DEEP_PB", "RED_BAR_RECLAIM_917"]}

    for sym, sess_list in sym_days.items():
        prev_c = None
        for day, bars in sess_list:
            if prev_c is None or len(bars) < 10:
                if bars: prev_c = bars[-1]["c"]
                continue
            bmap = {b["hhmm"]: b for b in bars}
            b15, b16, b17, b18 = bmap.get("09:15"), bmap.get("09:16"), bmap.get("09:17"), bmap.get("09:18")
            if not (b15 and b16 and b17 and b18):
                prev_c = bars[-1]["c"]
                continue

            gap_pct = (b15["o"] - prev_c) / prev_c * 100.0
            after17 = [b for b in bars if "09:18" <= b["hhmm"] <= "09:30"]
            after18 = [b for b in bars if "09:19" <= b["hhmm"] <= "09:30"]
            bucket = "is" if day in train_days else "oos"

            # 1) Shallow pullback (<50% of 09:15 range) & continuation
            if abs(gap_pct) >= 1.5:
                side = "LONG" if gap_pct > 0 else "SHORT"
                rng15 = max(b15["h"] - b15["l"], 1e-6)
                if side == "LONG" and b17["c"] > b15["o"] and min(b16["l"], b17["l"]) >= b15["l"] + 0.5 * rng15:
                    ep = b17["c"]; sl = min(b15["l"], b16["l"], b17["l"]); rp = (ep - sl) / ep
                    if 0.002 <= rp <= 0.03:
                        setups["GAP_CONT_SHALLOW_PB"][bucket].append({"r_mult": sim_exit(after17, ep, sl, ep + 1.5 * (ep - sl), "LONG")})
                elif side == "SHORT" and b17["c"] < b15["o"] and max(b16["h"], b17["h"]) <= b15["h"] - 0.5 * rng15:
                    ep = b17["c"]; sl = max(b15["h"], b16["h"], b17["h"]); rp = (sl - ep) / ep
                    if 0.002 <= rp <= 0.03:
                        setups["GAP_CONT_SHALLOW_PB"][bucket].append({"r_mult": sim_exit(after17, ep, sl, ep - 1.5 * (sl - ep), "SHORT")})

            # 2) Unfilled FVG Space between 09:15 & 09:17
            if abs(gap_pct) >= 1.5:
                if gap_pct > 0 and b17["l"] > b15["h"]:
                    ep = b17["c"]; sl = b15["h"]; rp = (ep - sl) / ep
                    if 0.002 <= rp <= 0.03:
                        setups["GAP_CONT_FVG_SPACE"][bucket].append({"r_mult": sim_exit(after17, ep, sl, ep + 1.5 * (ep - sl), "LONG")})
                elif gap_pct < 0 and b17["h"] < b15["l"]:
                    ep = b17["c"]; sl = b15["l"]; rp = (sl - ep) / ep
                    if 0.002 <= rp <= 0.03:
                        setups["GAP_CONT_FVG_SPACE"][bucket].append({"r_mult": sim_exit(after17, ep, sl, ep - 1.5 * (sl - ep), "SHORT")})

            # 3) Deep pullback / Failed gap (>60% retrace & reversal close) -> FADE
            if abs(gap_pct) >= 2.0:
                hi3 = max(b15["h"], b16["h"], b17["h"]); lo3 = min(b15["l"], b16["l"], b17["l"])
                if gap_pct > 0 and b17["c"] < b15["o"] and b17["c"] < b17["o"] and (hi3 - b17["c"]) / max(hi3 - lo3, 1e-6) >= 0.60:
                    ep = b17["c"]; sl = hi3; rp = (sl - ep) / ep
                    if 0.002 <= rp <= 0.03:
                        setups["GAP_FADE_DEEP_PB"][bucket].append({"r_mult": sim_exit(after17, ep, sl, ep - 1.5 * (sl - ep), "SHORT")})
                elif gap_pct < 0 and b17["c"] > b15["o"] and (b17["c"] - lo3) / max(hi3 - lo3, 1e-6) >= 0.60:
                    ep = b17["c"]; sl = lo3; rp = (ep - sl) / ep
                    if 0.002 <= rp <= 0.03:
                        setups["GAP_FADE_DEEP_PB"][bucket].append({"r_mult": sim_exit(after17, ep, sl, ep + 1.5 * (ep - sl), "LONG")})

            # 4) Red bar at 09:15 or 09:16 after Gap Up -> Reclaim high at 09:17 or 09:18
            if gap_pct >= 1.5:
                if b16["c"] < b16["o"] and b17["c"] > b16["h"]:
                    ep = b17["c"]; sl = min(b15["l"], b16["l"], b17["l"]); rp = (ep - sl) / ep
                    if 0.002 <= rp <= 0.03:
                        setups["RED_BAR_RECLAIM_917"][bucket].append({"r_mult": sim_exit(after17, ep, sl, ep + 1.5 * (ep - sl), "LONG")})
                elif b16["c"] < b16["o"] and b18["c"] > b16["h"]:
                    ep = b18["c"]; sl = min(b15["l"], b16["l"], b17["l"], b18["l"]); rp = (ep - sl) / ep
                    if 0.002 <= rp <= 0.03:
                        setups["RED_BAR_RECLAIM_917"][bucket].append({"r_mult": sim_exit(after18, ep, sl, ep + 1.5 * (ep - sl), "LONG")})

            prev_c = bars[-1]["c"]

    out = {"stocks": len(sym_days), "sessions": len(all_days), "setups": {}}
    for k, v in setups.items():
        tr = summarize(v["is"], len(train_days))
        oos = summarize(v["oos"], len(oos_days))
        al = summarize(v["is"] + v["oos"], len(all_days))
        out["setups"][k] = {"TRAIN": tr, "OOS": oos, "ALL": al}
        print(f"\n[{k}]")
        print(f"  TRAIN: N={tr['trades']} ({tr['per_wk']}/wk) WR={tr['wr']}% PF={tr['pf']} E(R)={tr['exp_r']} Net={tr['net_r']}R DD={tr['dd_r']}R")
        print(f"  OOS  : N={oos['trades']} ({oos['per_wk']}/wk) WR={oos['wr']}% PF={oos['pf']} E(R)={oos['exp_r']} Net={oos['net_r']}R DD={oos['dd_r']}R")
        print(f"  ALL  : N={al['trades']} ({al['per_wk']}/wk) WR={al['wr']}% PF={al['pf']} E(R)={al['exp_r']} Net={al['net_r']}R DD={al['dd_r']}R")

    json.dump(out, open(OUT_PATH, "w", encoding="utf-8"), indent=2)


if __name__ == "__main__":
    main()
