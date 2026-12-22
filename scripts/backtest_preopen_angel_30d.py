"""
30-Day Angel One 1-Minute Backtest for 09:15-09:30 Opening Gap Scalps
Fetches 30 days of 1m NSE candles for Top 150 active/high-turnover stocks (cached in data/ohlcv_1m_30d_cache/)
and backtests SHAKTIPUMP Pause-Breakout (LONG), CYIENT Blow-Off Fade (SHORT), and GAP_FADE_DEEP_PB.
Splits: First 55% sessions = Train | Last 45% sessions = OOS. Friction: 0.07% MIS RT.
"""
import datetime
import json
import math
import os
import statistics
import time
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

from backend_py.engine.angel_engine import angel_engine
from backend_py.engine.market_engine import MarketEngine

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(BASE_DIR, "data", "ohlcv_1m_30d_cache")
OUT_PATH = os.path.join(BASE_DIR, "data", "backtest_preopen_angel_30d.json")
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


def sim_exit(bars_after: List[Dict[str, Any]], ep: float, sl: float, tgt: float, side: str) -> Optional[float]:
    rp = abs(ep - sl) / ep
    if rp < 0.002 or rp > 0.05: return None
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
    os.makedirs(CACHE_DIR, exist_ok=True)
    angel_engine.authenticate()
    me = MarketEngine.get_instance()

    # Select Top 150 active/high-turnover NSE stocks + key examples
    must_have = ["SHAKTIPUMP", "CYIENT", "MANINDS", "PGEL", "KEI", "COFORGE"]
    cands = [
        (sym, float(m.get("turnoverCr") or 0.0), float(m.get("avgVol20") or 0.0))
        for sym, m in me.stock_metrics.items()
        if float(m.get("avgVol20") or 0.0) >= 500_000 and float(m.get("turnoverCr") or 0.0) >= 25.0
    ]
    cands.sort(key=lambda x: -x[1])
    syms = list(dict.fromkeys(must_have + [x[0] for x in cands]))[:150]

    end_dt = datetime.datetime.now()
    start_dt = end_dt - datetime.timedelta(days=42)  # ~30 trading sessions
    from_str = start_dt.strftime("%Y-%m-%d 09:15")
    to_str = end_dt.strftime("%Y-%m-%d 15:30")

    sym_days: Dict[str, List[Tuple[str, List[Dict[str, Any]]]]] = {}
    all_days_set = set()

    for idx, sym in enumerate(syms):
        cf = os.path.join(CACHE_DIR, f"{sym}.json")
        bars = None
        if os.path.exists(cf):
            try:
                bars = json.load(open(cf, "r", encoding="utf-8"))
            except Exception:
                bars = None
        if not bars:
            bars = angel_engine.get_historical_candles(sym, from_date=from_str, to_date=to_str, interval="1m")
            if bars:
                json.dump(bars, open(cf, "w", encoding="utf-8"))
            time.sleep(0.38)
        if not bars:
            continue
        by_day = defaultdict(list)
        for r in bars:
            dt = str(r.get("date") or "")
            day = dt[:10]
            hhmm = dt[11:16]
            if "09:15" <= hhmm <= "15:30":
                by_day[day].append({"hhmm": hhmm, "o": float(r["open"]), "h": float(r["high"]), "l": float(r["low"]), "c": float(r["close"]), "v": float(r["volume"])})
                all_days_set.add(day)
        if len(by_day) >= 5:
            sym_days[sym] = [(d, by_day[d]) for d in sorted(by_day.keys())]

    all_days = sorted(all_days_set)
    split = int(len(all_days) * 0.55)
    train_days, oos_days = set(all_days[:split]), set(all_days[split:])

    res = {k: {"is": [], "oos": []} for k in [
        "SHAKTI_PAUSE_GAP15_LONG", "SHAKTI_PAUSE_GAP30_LONG",
        "CYIENT_BLOWOFF_916_SHORT", "CYIENT_BLOWOFF_917_SHORT",
        "GAP_FADE_DEEP_PB_20"
    ]}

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

            for key, g_min in [("SHAKTI_PAUSE_GAP15_LONG", 1.5), ("SHAKTI_PAUSE_GAP30_LONG", 3.0)]:
                if gap_pct >= g_min and m15_pct >= 1.0 and rng15 > 0 and rng16 <= 0.45 * rng15 and b16["v"] < b15["v"] and b16["l"] >= b15["l"] + 0.55 * rng15:
                    trig = max(b16["h"], b15["h"])
                    sl = min(b16["l"], b15["l"] + 0.5 * rng15)
                    for ix, fb in enumerate(bars):
                        if "09:17" <= fb["hhmm"] <= "09:22" and fb["c"] > trig:
                            r = sim_exit(bars[ix+1:], fb["c"], sl, fb["c"] + 1.5 * (fb["c"] - sl), "LONG")
                            if r is not None: res[key][bucket].append(r)
                            break

            if gap_pct >= 1.5 and m15_pct >= 2.5 and b16["c"] < b16["o"] and b16["c"] < (b15["o"] + b15["c"]) / 2.0:
                ep = b16["c"]; sl = max(b15["h"], b16["h"])
                after16 = [b for b in bars if "09:17" <= b["hhmm"] <= "09:30"]
                r = sim_exit(after16, ep, sl, ep - 1.5 * (sl - ep), "SHORT")
                if r is not None: res["CYIENT_BLOWOFF_916_SHORT"][bucket].append(r)

            if gap_pct >= 1.5 and m15_pct >= 2.0 and b17["c"] < (b15["o"] + b15["c"]) / 2.0:
                ep = b17["c"]; sl = max(b15["h"], b16["h"], b17["h"])
                after17 = [b for b in bars if "09:18" <= b["hhmm"] <= "09:30"]
                r = sim_exit(after17, ep, sl, ep - 1.5 * (sl - ep), "SHORT")
                if r is not None: res["CYIENT_BLOWOFF_917_SHORT"][bucket].append(r)

            if abs(gap_pct) >= 2.0:
                hi3 = max(b15["h"], b16["h"], b17["h"]); lo3 = min(b15["l"], b16["l"], b17["l"])
                after17 = [b for b in bars if "09:18" <= b["hhmm"] <= "09:30"]
                if gap_pct > 0 and b17["c"] < b15["o"] and (hi3 - b17["c"]) / max(hi3 - lo3, 1e-6) >= 0.60:
                    r = sim_exit(after17, b17["c"], hi3, b17["c"] - 1.5 * (hi3 - b17["c"]), "SHORT")
                    if r is not None: res["GAP_FADE_DEEP_PB_20"][bucket].append(r)
                elif gap_pct < 0 and b17["c"] > b15["o"] and (b17["c"] - lo3) / max(hi3 - lo3, 1e-6) >= 0.60:
                    r = sim_exit(after17, b17["c"], lo3, b17["c"] + 1.5 * (b17["c"] - lo3), "LONG")
                    if r is not None: res["GAP_FADE_DEEP_PB_20"][bucket].append(r)

            prev_c = bars[-1]["c"]

    out = {"stocks_fetched": len(sym_days), "sessions": len(all_days), "date_range": [all_days[0], all_days[-1]] if all_days else [], "setups": {}}
    print(f"Fetched {len(sym_days)} stocks over {len(all_days)} sessions ({out['date_range']})")
    for k, v in res.items():
        tr, oos, al = summarize(v["is"], len(train_days)), summarize(v["oos"], len(oos_days)), summarize(v["is"]+v["oos"], len(all_days))
        out["setups"][k] = {"TRAIN": tr, "OOS": oos, "ALL": al}
        print(f"\n[{k}]")
        print(f"  TRAIN: N={tr['trades']} ({tr['per_wk']}/wk) WR={tr['wr']}% PF={tr['pf']} Net={tr['net_r']}R DD={tr['dd_r']}R")
        print(f"  OOS  : N={oos['trades']} ({oos['per_wk']}/wk) WR={oos['wr']}% PF={oos['pf']} Net={oos['net_r']}R DD={oos['dd_r']}R")
        print(f"  ALL  : N={al['trades']} ({al['per_wk']}/wk) WR={al['wr']}% CI={al['wilson']} PF={al['pf']} E(R)={al['exp_r']} Net={al['net_r']}R DD={al['dd_r']}R")
    json.dump(out, open(OUT_PATH, "w", encoding="utf-8"), indent=2)


if __name__ == "__main__":
    main()
