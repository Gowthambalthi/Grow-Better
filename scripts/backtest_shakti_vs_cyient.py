"""
Backtest: SHAKTIPUMP Tight High-Base Pause Breakout vs CYIENT 1m Blow-Off Fade
Corpus: data/ohlcv_1m_90d/*.json (92 NSE stocks, 1-minute bars, 09:15-09:30)
Tests:
  1. SHAKTIPUMP_TIGHT_PAUSE_LONG: Gap >= 2.0%, 09:15 green >= 1.0%, 09:16 tight pause
     (rng16 <= 0.45*rng15, vol16 < vol15, low16 in upper 45% of 09:15), enter on break of max(h15,h16) or h16 in 09:17-09:22
  2. CYIENT_BLOWOFF_FADE_SHORT: Gap >= 1.5%, 09:15 huge spike >= 2.5%, 09:16 red reversal
     closing below 09:15 midpoint, enter 09:16 close SHORT, SL = max(h15, h16)
  3. CYIENT_BLOWOFF_917_SHORT: Same blow-off >= 2.5% at 09:15, confirmed red at 09:16 or 09:17
Exit: 1.5R Target, Swing SL, Hard Exit 09:30 IST. Friction: 0.07% MIS RT.
"""
import glob, json, math, os, statistics
from collections import defaultdict
from typing import Any, Dict, List, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data", "ohlcv_1m_90d")
OUT_PATH = os.path.join(BASE_DIR, "data", "backtest_shakti_vs_cyient.json")
MIS_COST = 0.0007


def wilson_ci(wins: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    if n == 0: return (0.0, 0.0)
    p = wins / n; denom = 1.0 + z * z / n
    c = (p + z * z / (2.0 * n)) / denom
    h = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return (round(max(0.0, (c - h) * 100.0), 2), round(min(100.0, (c + h) * 100.0), 2))


def summarize(trades: List[float], days: int) -> Dict[str, Any]:
    n = len(trades)
    if n == 0: return {"trades": 0, "per_wk": 0.0, "wr": 0.0, "pf": 0.0, "exp_r": 0.0, "net_r": 0.0, "dd_r": 0.0}
    wins = sum(1 for r in trades if r > 0)
    gw = sum(r for r in trades if r > 0); gl = abs(sum(r for r in trades if r < 0))
    pf = round((gw / gl) if gl > 0 else (99.0 if gw > 0 else 0.0), 2)
    eq = peak = dd = 0.0
    for r in trades:
        eq += r; peak = max(peak, eq); dd = max(dd, peak - eq)
    return {
        "trades": n, "per_wk": round(n / max(days / 5.0, 1.0), 2),
        "wr": round(wins / n * 100.0, 2), "wilson": list(wilson_ci(wins, n)),
        "pf": pf, "exp_r": round(sum(trades) / n, 4), "net_r": round(sum(trades), 2), "dd_r": round(dd, 2),
    }


def sim_exit(bars_after: List[Dict[str, Any]], ep: float, sl: float, tgt: float, side: str) -> float:
    rp = abs(ep - sl) / ep
    if rp < 0.002 or rp > 0.04: return None
    ex = None; last_c = ep
    for b in bars_after:
        if b["hhmm"] > "09:30": break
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


def main():
    files = sorted(glob.glob(os.path.join(DATA_DIR, "*.json")))
    sym_days = {}; all_days_set = set()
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
        if by_day: sym_days[sym] = [(d, by_day[d]) for d in sorted(by_day.keys())]

    all_days = sorted(all_days_set)
    split = int(len(all_days) * 0.55)
    train_days, oos_days = set(all_days[:split]), set(all_days[split:])
    res = {k: {"is": [], "oos": []} for k in ["SHAKTI_PAUSE_BO_LONG", "SHAKTI_PAUSE_GAP1_LONG", "CYIENT_BLOWOFF_916_SHORT", "CYIENT_BLOWOFF_917_SHORT"]}

    for sym, sess_list in sym_days.items():
        prev_c = None
        for day, bars in sess_list:
            if prev_c is None or len(bars) < 10:
                if bars: prev_c = bars[-1]["c"]
                continue
            bmap = {b["hhmm"]: b for b in bars}
            b15, b16, b17 = bmap.get("09:15"), bmap.get("09:16"), bmap.get("09:17")
            if not (b15 and b16 and b17):
                prev_c = bars[-1]["c"]; continue
            gap_pct = (b15["o"] - prev_c) / prev_c * 100.0
            m15_pct = (b15["c"] - b15["o"]) / b15["o"] * 100.0
            rng15 = b15["h"] - b15["l"]; rng16 = b16["h"] - b16["l"]
            bucket = "is" if day in train_days else "oos"

            # 1) SHAKTIPUMP-style: Gap >= 2% (or >=1%), 09:15 green >= 1%, 09:16 tight pause in upper 45%, breakout in 09:17-09:22
            for key, g_min in [("SHAKTI_PAUSE_BO_LONG", 2.0), ("SHAKTI_PAUSE_GAP1_LONG", 1.0)]:
                if gap_pct >= g_min and m15_pct >= 1.0 and rng15 > 0 and rng16 <= 0.45 * rng15 and b16["v"] < b15["v"] and b16["l"] >= b15["l"] + 0.55 * rng15:
                    trig = max(b16["h"], b15["h"])
                    sl = min(b16["l"], b15["l"] + 0.5 * rng15)
                    for idx, fb in enumerate(bars):
                        if "09:17" <= fb["hhmm"] <= "09:22" and fb["c"] > trig:
                            r = sim_exit(bars[idx+1:], fb["c"], sl, fb["c"] + 1.5 * (fb["c"] - sl), "LONG")
                            if r is not None: res[key][bucket].append(r)
                            break

            # 2) CYIENT-style 9:16 Blow-Off Fade: Gap >= 1.5%, 09:15 huge spike >= 2.5%, 09:16 red close below 09:15 midpoint
            if gap_pct >= 1.5 and m15_pct >= 2.5 and b16["c"] < b16["o"] and b16["c"] < (b15["o"] + b15["c"]) / 2.0:
                ep = b16["c"]; sl = max(b15["h"], b16["h"])
                after16 = [b for b in bars if "09:17" <= b["hhmm"] <= "09:30"]
                r = sim_exit(after16, ep, sl, ep - 1.5 * (sl - ep), "SHORT")
                if r is not None: res["CYIENT_BLOWOFF_916_SHORT"][bucket].append(r)

            # 3) CYIENT-style 9:17 Blow-Off Fade: Gap >= 1.5%, 09:15 spike >= 2.0%, 09:17 closes below 09:15 midpoint
            if gap_pct >= 1.5 and m15_pct >= 2.0 and b17["c"] < (b15["o"] + b15["c"]) / 2.0:
                ep = b17["c"]; sl = max(b15["h"], b16["h"], b17["h"])
                after17 = [b for b in bars if "09:18" <= b["hhmm"] <= "09:30"]
                r = sim_exit(after17, ep, sl, ep - 1.5 * (sl - ep), "SHORT")
                if r is not None: res["CYIENT_BLOWOFF_917_SHORT"][bucket].append(r)

            prev_c = bars[-1]["c"]

    out = {}
    for k, v in res.items():
        tr, oos, al = summarize(v["is"], len(train_days)), summarize(v["oos"], len(oos_days)), summarize(v["is"]+v["oos"], len(all_days))
        out[k] = {"TRAIN": tr, "OOS": oos, "ALL": al}
        print(f"\n[{k}]")
        print(f"  TRAIN: N={tr['trades']} ({tr['per_wk']}/wk) WR={tr['wr']}% PF={tr['pf']} Net={tr['net_r']}R DD={tr['dd_r']}R")
        print(f"  OOS  : N={oos['trades']} ({oos['per_wk']}/wk) WR={oos['wr']}% PF={oos['pf']} Net={oos['net_r']}R DD={oos['dd_r']}R")
        print(f"  ALL  : N={al['trades']} ({al['per_wk']}/wk) WR={al['wr']}% PF={al['pf']} Net={al['net_r']}R DD={al['dd_r']}R")
    json.dump(out, open(OUT_PATH, "w", encoding="utf-8"), indent=2)


if __name__ == "__main__":
    main()
