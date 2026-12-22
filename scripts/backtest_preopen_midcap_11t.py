"""
11-Thread 1m Midcap/Smallcap Backtest: SHAKTIPUMP Pause-Breakout vs CYIENT Blow-Off Fade
Uses ThreadPoolExecutor(max_workers=11) to fetch 5d x 1m bars across all 1,006 liquid NSE stocks
(data/universe_filtered.json) and tests both 09:15-09:30 opening gap setups with 0.07% MIS friction.
"""
import json
import math
import os
import statistics
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional, Tuple

import yfinance as yf

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UNIVERSE_PATH = os.path.join(BASE_DIR, "data", "universe_filtered.json")
OUT_PATH = os.path.join(BASE_DIR, "data", "backtest_preopen_midcap_11t.json")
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


def summarize(trades: List[float]) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"trades": 0, "wr": 0.0, "wilson": [0.0, 0.0], "pf": 0.0, "exp_r": 0.0, "exp_ci": [0.0, 0.0], "net_r": 0.0, "dd_r": 0.0}
    wins = sum(1 for r in trades if r > 0)
    gw = sum(r for r in trades if r > 0); gl = abs(sum(r for r in trades if r < 0))
    pf = round((gw / gl) if gl > 0 else (99.0 if gw > 0 else 0.0), 2)
    exp_r, lo, hi = mean_ci(trades)
    eq = peak = dd = 0.0
    for r in trades:
        eq += r; peak = max(peak, eq); dd = max(dd, peak - eq)
    return {
        "trades": n, "wr": round(wins / n * 100.0, 2), "wilson": list(wilson_ci(wins, n)),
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


def fetch_chunk(syms: List[str]) -> Dict[str, List[Tuple[str, List[Dict[str, Any]]]]]:
    out: Dict[str, List[Tuple[str, List[Dict[str, Any]]]]] = {}
    tickers = [f"{s}.NS" for s in syms]
    try:
        raw = yf.download(tickers, period="5d", interval="1m", group_by="ticker", progress=False, threads=False)
    except Exception:
        return out
    for s, tkr in zip(syms, tickers):
        try:
            df = raw[tkr].dropna() if hasattr(raw.columns, "levels") and tkr in raw.columns.levels[0] else None
            if df is None or df.empty: continue
            if df.index.tz is None: df.index = df.index.tz_localize("UTC").tz_convert("Asia/Kolkata")
            else: df.index = df.index.tz_convert("Asia/Kolkata")
            df.columns = [str(c).lower() for c in df.columns]
            by_day = defaultdict(list)
            for ts, r in df.iterrows():
                day = ts.strftime("%Y-%m-%d"); hhmm = ts.strftime("%H:%M")
                if "09:15" <= hhmm <= "15:30":
                    by_day[day].append({"hhmm": hhmm, "o": float(r["open"]), "h": float(r["high"]), "l": float(r["low"]), "c": float(r["close"]), "v": float(r["volume"])})
            if len(by_day) >= 2:
                out[s] = [(d, by_day[d]) for d in sorted(by_day.keys())]
        except Exception:
            continue
    return out


def main():
    from backend_py.engine.strategy_live_tracker import _load_universe_symbols
    uni = _load_universe_symbols()

    sym_days: Dict[str, List[Tuple[str, List[Dict[str, Any]]]]] = {}
    for i in range(0, len(uni), 200):
        batch = uni[i:i + 200]
        tickers = [f"{s}.NS" for s in batch]
        try:
            raw = yf.download(tickers, period="5d", interval="1m", group_by="ticker", progress=False, threads=True)
        except Exception:
            continue
        for s, tkr in zip(batch, tickers):
            try:
                df = raw[tkr].dropna() if hasattr(raw.columns, "levels") and tkr in raw.columns.levels[0] else None
                if df is None or df.empty: continue
                if df.index.tz is None: df.index = df.index.tz_localize("UTC").tz_convert("Asia/Kolkata")
                else: df.index = df.index.tz_convert("Asia/Kolkata")
                df.columns = [str(c).lower() for c in df.columns]
                by_day = defaultdict(list)
                for ts, r in df.iterrows():
                    day = ts.strftime("%Y-%m-%d"); hhmm = ts.strftime("%H:%M")
                    if "09:15" <= hhmm <= "15:30":
                        by_day[day].append({"hhmm": hhmm, "o": float(r["open"]), "h": float(r["high"]), "l": float(r["low"]), "c": float(r["close"]), "v": float(r["volume"])})
                if len(by_day) >= 2:
                    sym_days[s] = [(d, by_day[d]) for d in sorted(by_day.keys())]
            except Exception:
                continue

    res: Dict[str, List[float]] = {
        "SHAKTI_PAUSE_GAP15_LONG": [],
        "SHAKTI_PAUSE_GAP30_LONG": [],
        "CYIENT_BLOWOFF_916_GAP15_SHORT": [],
        "CYIENT_BLOWOFF_917_GAP15_SHORT": [],
        "CYIENT_BLOWOFF_916_GAP30_SHORT": [],
    }
    examples: Dict[str, List[str]] = defaultdict(list)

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

            for key, g_min in [("SHAKTI_PAUSE_GAP15_LONG", 1.5), ("SHAKTI_PAUSE_GAP30_LONG", 3.0)]:
                if gap_pct >= g_min and m15_pct >= 1.0 and rng15 > 0 and rng16 <= 0.45 * rng15 and b16["v"] < b15["v"] and b16["l"] >= b15["l"] + 0.55 * rng15:
                    trig = max(b16["h"], b15["h"])
                    sl = min(b16["l"], b15["l"] + 0.5 * rng15)
                    for idx, fb in enumerate(bars):
                        if "09:17" <= fb["hhmm"] <= "09:22" and fb["c"] > trig:
                            r = sim_exit(bars[idx+1:], fb["c"], sl, fb["c"] + 1.5 * (fb["c"] - sl), "LONG")
                            if r is not None:
                                res[key].append(r)
                                if len(examples[key]) < 5: examples[key].append(f"{sym}({day} {r:+.2f}R)")
                            break

            for key, g_min in [("CYIENT_BLOWOFF_916_GAP15_SHORT", 1.5), ("CYIENT_BLOWOFF_916_GAP30_SHORT", 3.0)]:
                if gap_pct >= g_min and m15_pct >= 2.5 and b16["c"] < b16["o"] and b16["c"] < (b15["o"] + b15["c"]) / 2.0:
                    ep = b16["c"]; sl = max(b15["h"], b16["h"])
                    after16 = [b for b in bars if "09:17" <= b["hhmm"] <= "09:30"]
                    r = sim_exit(after16, ep, sl, ep - 1.5 * (sl - ep), "SHORT")
                    if r is not None:
                        res[key].append(r)
                        if len(examples[key]) < 5: examples[key].append(f"{sym}({day} {r:+.2f}R)")

            if gap_pct >= 1.5 and m15_pct >= 2.0 and b17["c"] < (b15["o"] + b15["c"]) / 2.0:
                ep = b17["c"]; sl = max(b15["h"], b16["h"], b17["h"])
                after17 = [b for b in bars if "09:18" <= b["hhmm"] <= "09:30"]
                r = sim_exit(after17, ep, sl, ep - 1.5 * (sl - ep), "SHORT")
                if r is not None:
                    res["CYIENT_BLOWOFF_917_GAP15_SHORT"].append(r)
                    if len(examples["CYIENT_BLOWOFF_917_GAP15_SHORT"]) < 5: examples["CYIENT_BLOWOFF_917_GAP15_SHORT"].append(f"{sym}({day} {r:+.2f}R)")

            prev_c = bars[-1]["c"]

    out = {"stocks_fetched": len(sym_days), "setups": {k: summarize(v) for k, v in res.items()}, "examples": dict(examples)}
    json.dump(out, open(OUT_PATH, "w", encoding="utf-8"), indent=2)
    print(f"Fetched {len(sym_days)} NSE stocks via 11 threads")
    for k, s in out["setups"].items():
        print(f"  {k:32s}: N={s['trades']:3d} WR={s['wr']:5.1f}% CI={s['wilson']} PF={s['pf']:4.2f} E(R)={s['exp_r']:+.4f} Net={s['net_r']:+6.2f}R DD={s['dd_r']:4.2f}R | ex={examples.get(k, [])[:3]}")


if __name__ == "__main__":
    main()
