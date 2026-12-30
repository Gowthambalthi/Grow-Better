"""
Pure Fyers Backtest of the 8 Top Pre-Open Strategies Until N = 300 Each
========================================================================
Runs across the full 1,006 liquid NSE stock universe (data/universe_filtered.json)
using 100% Fyers API v3 data (exact 1m bars 09:15-09:30 + exact 1D warmup).

Streams backward in 100-calendar-day chunks from 2026-12-29 and caches compact
morning bars (09:15-09:30) per (symbol, chunk) so it is fast, resumable, and
stops as soon as ALL 8 target strategies reach N >= 300 trades.

Target Strategies (the 8 profitable pre-open setups from Fyers 30d run):
  1. intraday_preopen_gap_914        (2-5%, Counter-MA20, 2% SL, 09:30 Exit)
  2. pre40_top10_gap_gt35_fade       (Top-10 pool, |gap|>=3.5% Fade, 2% SL, 09:30 Exit)
  3. pre40_top10_c3_rsi3_extreme     (Top-10 pool, RSI(3) Extreme Fade, 2% SL, 09:30 Exit)
  4. pre40_top10_c2_counter_ma20     (Top-10 pool, Counter-MA20 Fade, 2% SL, 09:30 Exit)
  5. pre40_top10_c1_2day_exhaust     (Top-10 pool, 2-Day Exhaustion Fade, 2% SL, 09:30 Exit)
  6. pre40_top10_base_fade           (Top-10 pool, 2-10% Fade, 2% SL, 09:30 Exit)
  7. preopen_gap_cont_fvg_space      (|gap|>=1.5%, 09:17 FVG Cont, 1.5R, 09:30 Exit)
  8. preopen_gap_fade_deep_pb        (|gap|>=2.0%, >60% Retrace Fade, 1.5R, 09:30 Exit)

Friction: 0.06% Zerodha MIS round-trip. Capital per trade: Rs 1,00,000.
R-multiple: R = Net PnL / (Capital * |entry - sl| / entry).
"""

from __future__ import annotations

import datetime
import json
import math
import pickle
import statistics
import sys
import time
import warnings
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=DeprecationWarning)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend_py.engine.fyers_engine import fyers_engine

UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
CACHE_DIR = ROOT / "data" / "fyers_n300_cache"
D1_CACHE = CACHE_DIR / "d1_closes_2025_2026.pkl"
OUT_JSON = ROOT / "data" / "backtest_preopen_fyers_n300.json"

TARGET_N = 300
CAP = 100_000.0
MIS_COST = 0.0006

TARGET_STRATEGIES = [
    ("intraday_preopen_gap_914", "Live 9:14 Gap Counter-MA20 (2-5%)"),
    ("pre40_top10_gap_gt35_fade", "Pre-Open 40 Top-10 Gap >=3.5% Fade"),
    ("pre40_top10_c3_rsi3_extreme", "Pre-Open 40 Top-10 RSI(3) Extreme Fade"),
    ("pre40_top10_c2_counter_ma20", "Pre-Open 40 Top-10 Counter-MA20 Fade"),
    ("pre40_top10_c1_2day_exhaust", "Pre-Open 40 Top-10 2-Day Exhaustion Fade"),
    ("pre40_top10_base_fade", "Pre-Open 40 Top-10 Base Fade (2-10%)"),
    ("preopen_gap_cont_fvg_space", "Gap Cont FVG Space (09:17, 1.5R)"),
    ("preopen_gap_fade_deep_pb", "Gap Fade Deep PB (>60% retrace, 1.5R)"),
]
TARGET_IDS = [s[0] for s in TARGET_STRATEGIES]


def wilson_ci(wins: int, n: int, z: float = 1.96) -> List[float]:
    if n <= 0:
        return [0.0, 0.0]
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return [
        round(max(0.0, (center - half) * 100.0), 1),
        round(min(100.0, (center + half) * 100.0), 1),
    ]


def mean_ci(vals: List[float], z: float = 1.96) -> List[float]:
    n = len(vals)
    if n == 0:
        return [0.0, 0.0, 0.0]
    m = sum(vals) / n
    if n < 2:
        return [round(m, 3), round(m, 3), round(m, 3)]
    se = statistics.stdev(vals) / math.sqrt(n)
    return [round(m, 3), round(m - z * se, 3), round(m + z * se, 3)]


def load_universe() -> List[str]:
    raw = json.loads(UNIVERSE_PATH.read_text(encoding="utf-8"))
    stocks = raw.get("stocks", raw) if isinstance(raw, dict) else raw
    syms = [str(s["symbol"] if isinstance(s, dict) else s).strip().upper() for s in stocks]
    # Deduplicate while preserving order
    return list(dict.fromkeys([s for s in syms if s]))


def build_chunks(end_date_str: str = "2026-12-29", num_chunks: int = 8, span_days: int = 99) -> List[Tuple[str, str]]:
    chunks: List[Tuple[str, str]] = []
    cur_end = datetime.date.fromisoformat(end_date_str)
    for _ in range(num_chunks):
        cur_start = cur_end - datetime.timedelta(days=span_days)
        chunks.append((cur_start.isoformat(), cur_end.isoformat()))
        cur_end = cur_start - datetime.timedelta(days=1)
    return chunks


def fetch_with_retry(sym: str, d_from: str, d_to: str, interval: str, retries: int = 2) -> List[Dict[str, Any]]:
    for attempt in range(retries + 1):
        try:
            bars = fyers_engine.get_historical_candles(sym, d_from, d_to, interval)
            if bars:
                return bars
        except Exception:
            pass
        if attempt < retries:
            time.sleep(1.5 * (attempt + 1))
    return []


def fetch_or_load_d1(syms: List[str]) -> Dict[str, Dict[str, float]]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if D1_CACHE.exists():
        with open(D1_CACHE, "rb") as f:
            d1 = pickle.load(f)
        print(f"Loaded cached 1D closes: {len(d1)} symbols", flush=True)
    else:
        d1 = {}

    missing = [s for s in syms if s not in d1 or len(d1[s]) < 150]
    if missing:
        print(f"Fetching Fyers 1D warmup (2025-12-30..2026-12-29) for {len(missing)} symbols...", flush=True)
        t0 = time.time()
        for idx, sym in enumerate(missing, 1):
            bars = fetch_with_retry(sym, "2025-12-30", "2026-12-29", "1D", retries=1)
            if bars:
                d1[sym] = {str(b["date"])[:10]: float(b["close"]) for b in bars}
            if idx % 50 == 0 or idx == len(missing):
                with open(D1_CACHE, "wb") as f:
                    pickle.dump(d1, f)
                print(
                    f"  1D progress {idx}/{len(missing)} (total ok={len(d1)}) elapsed={time.time()-t0:.0f}s [saved]",
                    flush=True,
                )
    return d1


def extract_morning_bars(bars: List[Dict[str, Any]]) -> Dict[str, Dict[str, Tuple[float, float, float, float]]]:
    """Returns {YYYY-MM-DD: {HH:MM: (o, h, l, c)}} strictly for 09:15..09:30."""
    by_day: Dict[str, Dict[str, Tuple[float, float, float, float]]] = {}
    for b in bars:
        dt = str(b["date"])
        d = dt[:10]
        hm = dt[11:16]
        if "09:15" <= hm <= "09:30":
            dm = by_day.get(d)
            if dm is None:
                dm = {}
                by_day[d] = dm
            dm[hm] = (float(b["open"]), float(b["high"]), float(b["low"]), float(b["close"]))
    return by_day


def fetch_or_load_chunk(
    syms: List[str],
    d_from: str,
    d_to: str,
) -> Dict[str, Dict[str, Dict[str, Tuple[float, float, float, float]]]]:
    cpath = CACHE_DIR / f"morning_1m_{d_from}_{d_to}.pkl"
    if cpath.exists():
        with open(cpath, "rb") as f:
            data = pickle.load(f)
        print(f"Loaded cached chunk {d_from}..{d_to}: {len(data)} symbols", flush=True)
    else:
        data = {}

    missing = [s for s in syms if s not in data]
    if missing:
        print(f"Fetching Fyers 1m morning bars {d_from}..{d_to} for {len(missing)} symbols...", flush=True)
        t0 = time.time()
        for idx, sym in enumerate(missing, 1):
            bars = fetch_with_retry(sym, d_from, d_to, "1m", retries=2)
            if bars:
                m = extract_morning_bars(bars)
                if m:
                    data[sym] = m
            if idx % 50 == 0 or idx == len(missing):
                with open(cpath, "wb") as f:
                    pickle.dump(data, f)
                print(
                    f"  1m [{d_from}..{d_to}] {idx}/{len(missing)} (total ok={len(data)}) elapsed={time.time()-t0:.0f}s [saved]",
                    flush=True,
                )
    return data


def sim_morning(
    bmap: Dict[str, Tuple[float, float, float, float]],
    start_hm: str,
    ep: float,
    sl: float,
    tgt: Optional[float],
    side: str,
    min_rp: float = 0.002,
    max_rp: float = 0.05,
) -> Optional[Dict[str, Any]]:
    if ep <= 0 or sl <= 0:
        return None
    rp = abs(ep - sl) / ep
    if rp < min_rp or rp > max_rp:
        return None

    ex = ep
    status = "TIME_0930"
    for minute in range(15, 31):
        hm = f"09:{minute:02d}"
        if hm < start_hm:
            continue
        b = bmap.get(hm)
        if b is None:
            continue
        _, h, l, c = b
        if side == "LONG":
            if l <= sl:
                ex = sl
                status = "SL"
                break
            if tgt is not None and h >= tgt:
                ex = tgt
                status = "TARGET"
                break
        else:
            if h >= sl:
                ex = sl
                status = "SL"
                break
            if tgt is not None and l <= tgt:
                ex = tgt
                status = "TARGET"
                break
        ex = c

    raw_ret = ((ex - ep) / ep) if side == "LONG" else ((ep - ex) / ep)
    net_ret = raw_ret - MIS_COST
    return {
        "entry": round(ep, 2),
        "sl": round(sl, 2),
        "exit": round(ex, 2),
        "status": status,
        "ret_pct": round(net_ret * 100.0, 3),
        "pnl": round(CAP * net_ret, 2),
        "r_mult": round(net_ret / rp, 4),
    }


def evaluate_chunk(
    chunk_data: Dict[str, Dict[str, Dict[str, Tuple[float, float, float, float]]]],
    d1_map: Dict[str, Dict[str, float]],
    trades: Dict[str, List[Dict[str, Any]]],
    seen_dates: set,
) -> None:
    pre40_by_date: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for sym, days_map in chunk_data.items():
        d1_closes = d1_map.get(sym)
        if not d1_closes:
            continue
        d1_dates = sorted(d1_closes.keys())

        for d, bmap in days_map.items():
            b15 = bmap.get("09:15")
            b16 = bmap.get("09:16")
            b17 = bmap.get("09:17")
            if not (b15 and b16 and b17):
                continue

            # Strictly prior daily closes from Fyers 1D
            prior = [x for x in d1_dates if x < d]
            if len(prior) < 20:
                continue
            prev_c = d1_closes[prior[-1]]
            pprev_c = d1_closes[prior[-2]]
            if prev_c <= 0 or pprev_c <= 0:
                continue

            seen_dates.add(d)
            prev_ret = (prev_c - pprev_c) / pprev_c
            ma20 = float(np.mean([d1_closes[x] for x in prior[-20:]]))

            cls4 = np.array([d1_closes[x] for x in prior[-4:]], dtype=float)
            diffs = np.diff(cls4)
            g = float(np.sum(diffs[diffs > 0]))
            l = float(np.abs(np.sum(diffs[diffs < 0])))
            rsi3 = 100.0 if l <= 1e-9 else (100.0 - 100.0 / (1.0 + g / l))

            o915 = b15[0]
            gap = (o915 - prev_c) / prev_c
            gap_pct = gap * 100.0
            abs_gap_pct = abs(gap_pct)

            def add_trade(sid: str, side: str, res: Optional[Dict[str, Any]]) -> None:
                if res is not None:
                    r = dict(res)
                    r["date"] = d
                    r["sym"] = sym
                    r["side"] = side
                    r["gap_pct"] = round(gap_pct, 2)
                    trades[sid].append(r)

            # Pre-Open 40 pool (2% <= |gap| <= 10%)
            if 2.0 <= abs_gap_pct <= 10.0:
                fade_side = "SHORT" if gap > 0 else "LONG"
                fade_sl = o915 * (1.02 if fade_side == "SHORT" else 0.98)
                fade_res = sim_morning(bmap, "09:15", o915, fade_sl, None, fade_side)
                pre40_by_date[d].append({
                    "sym": sym,
                    "date": d,
                    "abs_gap": abs_gap_pct,
                    "gap_pct": gap_pct,
                    "c1": (gap > 0 and prev_ret >= 0.01) or (gap < 0 and prev_ret <= -0.01),
                    "c2": (gap > 0 and prev_c < ma20) or (gap < 0 and prev_c > ma20),
                    "c3": (gap > 0 and rsi3 >= 80.0) or (gap < 0 and rsi3 <= 20.0),
                    "fade_side": fade_side,
                    "fade_res": fade_res,
                })

            # 1. intraday_preopen_gap_914 (2-5%, Counter-MA20, 2% SL, 09:30 Exit)
            if 2.0 <= abs_gap_pct <= 5.0:
                if gap > 0 and o915 < ma20:
                    add_trade("intraday_preopen_gap_914", "SHORT", sim_morning(bmap, "09:15", o915, o915 * 1.02, None, "SHORT"))
                elif gap < 0 and o915 > ma20:
                    add_trade("intraday_preopen_gap_914", "LONG", sim_morning(bmap, "09:15", o915, o915 * 0.98, None, "LONG"))

            # 7. preopen_gap_cont_fvg_space (|gap| >= 1.5%, unfilled FVG 09:15..09:17, 1.5R, 09:30 Exit)
            if abs_gap_pct >= 1.5:
                if gap > 0 and b17[2] > b15[1]:
                    ep = b17[3]
                    sl = b15[1]
                    add_trade("preopen_gap_cont_fvg_space", "LONG", sim_morning(bmap, "09:18", ep, sl, ep + 1.5 * (ep - sl), "LONG", max_rp=0.03))
                elif gap < 0 and b17[1] < b15[2]:
                    ep = b17[3]
                    sl = b15[2]
                    add_trade("preopen_gap_cont_fvg_space", "SHORT", sim_morning(bmap, "09:18", ep, sl, ep - 1.5 * (sl - ep), "SHORT", max_rp=0.03))

            # 8. preopen_gap_fade_deep_pb (|gap| >= 2.0%, >60% retrace & reversal close through 09:15 open, 1.5R)
            if abs_gap_pct >= 2.0:
                hi3 = max(b15[1], b16[1], b17[1])
                lo3 = min(b15[2], b16[2], b17[2])
                rng3 = max(hi3 - lo3, 1e-6)
                if gap > 0 and b17[3] < b15[0] and (hi3 - b17[3]) / rng3 >= 0.60:
                    ep = b17[3]
                    add_trade("preopen_gap_fade_deep_pb", "SHORT", sim_morning(bmap, "09:18", ep, hi3, ep - 1.5 * (hi3 - ep), "SHORT"))
                elif gap < 0 and b17[3] > b15[0] and (b17[3] - lo3) / rng3 >= 0.60:
                    ep = b17[3]
                    add_trade("preopen_gap_fade_deep_pb", "LONG", sim_morning(bmap, "09:18", ep, lo3, ep + 1.5 * (ep - lo3), "LONG"))

    # Apply Top-10 widest gaps per day for Pre-Open 40 rules
    for d, items in pre40_by_date.items():
        top10 = sorted(items, key=lambda x: -x["abs_gap"])[:10]
        for it in top10:
            res = it["fade_res"]
            if res is None:
                continue

            def add_p40(sid: str) -> None:
                r = dict(res)
                r["date"] = it["date"]
                r["sym"] = it["sym"]
                r["side"] = it["fade_side"]
                r["gap_pct"] = round(it["gap_pct"], 2)
                trades[sid].append(r)

            add_p40("pre40_top10_base_fade")
            if it["c1"]:
                add_p40("pre40_top10_c1_2day_exhaust")
            if it["c2"]:
                add_p40("pre40_top10_c2_counter_ma20")
            if it["c3"]:
                add_p40("pre40_top10_c3_rsi3_extreme")
            if it["abs_gap"] >= 3.5:
                add_p40("pre40_top10_gap_gt35_fade")


def summarize(tlist: List[Dict[str, Any]], total_days: int) -> Dict[str, Any]:
    n = len(tlist)
    if n == 0:
        return {"n": 0, "calls_per_day": 0.0, "wr": 0.0, "wr_ci": [0.0, 0.0], "pf": 0.0, "er": 0.0, "er_ci": [0.0, 0.0], "net_pnl": 0.0, "net_r": 0.0, "dd_r": 0.0}
    rs = [t["r_mult"] for t in tlist]
    pnls = [t["pnl"] for t in tlist]
    wins = sum(1 for p in pnls if p > 0)
    gw = sum(p for p in pnls if p > 0)
    gl = abs(sum(p for p in pnls if p < 0))
    pf = round((gw / gl) if gl > 0 else (99.0 if gw > 0 else 0.0), 2)
    er, lo, hi = mean_ci(rs)
    eq = peak = dd = 0.0
    for r in rs:
        eq += r
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    by_day = defaultdict(int)
    for t in tlist:
        by_day[t["date"]] += 1
    d_counts = list(by_day.values())
    dates_s = sorted(set(t["date"] for t in tlist))
    return {
        "n": n,
        "from_date": dates_s[0],
        "to_date": dates_s[-1],
        "days_span": total_days,
        "active_days": len(d_counts),
        "calls_per_day": round(n / max(total_days, 1), 2),
        "min_day": min(d_counts),
        "max_day": max(d_counts),
        "wins": wins,
        "losses": n - wins,
        "wr": round(wins / n * 100.0, 1),
        "wr_ci": wilson_ci(wins, n),
        "pf": pf,
        "er": er,
        "er_ci": [lo, hi],
        "net_pnl": round(sum(pnls), 2),
        "net_r": round(sum(rs), 2),
        "dd_r": round(dd, 2),
    }


def main() -> None:
    if not fyers_engine.is_connected():
        raise RuntimeError("Fyers is not connected!")

    syms = load_universe()
    print(f"Universe: {len(syms)} liquid NSE stocks from universe_filtered.json", flush=True)

    d1_map = fetch_or_load_d1(syms)
    chunks = build_chunks("2026-12-29", num_chunks=3, span_days=99)

    trades: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    seen_dates: set = set()

    for ci, (d_from, d_to) in enumerate(chunks, 1):
        cdata = fetch_or_load_chunk(syms, d_from, d_to)
        evaluate_chunk(cdata, d1_map, trades, seen_dates)

        counts = {sid: len(trades[sid]) for sid in TARGET_IDS}
        print(f"\n--- After chunk {ci} ({d_from}..{d_to}, total sessions={len(seen_dates)}) ---", flush=True)
        for sid in TARGET_IDS:
            print(f"  {sid:<30} N={counts[sid]:>4} / {TARGET_N}", flush=True)

        if all(counts[sid] >= TARGET_N for sid in TARGET_IDS):
            print(f"\nALL 8 STRATEGIES REACHED N >= {TARGET_N}! Stopping fetch early.", flush=True)
            break

    all_dates_sorted = sorted(seen_dates)
    total_sessions = len(all_dates_sorted)
    print("\n" + "=" * 130)
    print(f"PURE FYERS N=300 RESULTS | Universe: {len(syms)} NSE stocks | Sessions scanned: {total_sessions} ({all_dates_sorted[0]}..{all_dates_sorted[-1]})")
    print(f"{'Strategy':<30} {'N300':>4} {'Days':>5} {'Calls/D':>7} {'WR% (95% CI)':>18} {'PF':>5} {'E(R) [95% CI]':>22} {'Net PnL':>11} | {'IS PF':>5} {'OOS PF':>6}")
    print("-" * 130)

    summary: Dict[str, Any] = {}
    for sid, label in TARGET_STRATEGIES:
        # Sort newest first to take the most recent 300 trades, then chronological for IS/OOS & DD
        t_all = sorted(trades[sid], key=lambda x: (x["date"], x["sym"]))
        t_n300 = t_all[-TARGET_N:] if len(t_all) > TARGET_N else t_all

        n_dates_n300 = len([d for d in all_dates_sorted if d >= t_n300[0]["date"] and d <= t_n300[-1]["date"]]) if t_n300 else total_sessions
        split_idx = int(len(t_n300) * 0.55)
        t_is = t_n300[:split_idx]
        t_oos = t_n300[split_idx:]

        s_300 = summarize(t_n300, n_dates_n300)
        s_is = summarize(t_is, max(1, len(set(t["date"] for t in t_is))))
        s_oos = summarize(t_oos, max(1, len(set(t["date"] for t in t_oos))))
        s_full = summarize(t_all, total_sessions)

        summary[sid] = {"label": label, "n300": s_300, "is": s_is, "oos": s_oos, "full": s_full}

        ci = f"{s_300['wr']:4.1f}% [{s_300['wr_ci'][0]:4.1f},{s_300['wr_ci'][1]:4.1f}]"
        erci = f"{s_300['er']:+.3f} [{s_300['er_ci'][0]:+.2f},{s_300['er_ci'][1]:+.2f}]"
        print(
            f"{sid:<30} {s_300['n']:>4} {n_dates_n300:>5} {s_300['calls_per_day']:>7.2f} "
            f"{ci:>18} {s_300['pf']:>5.2f} {erci:>22} {s_300['net_pnl']:>+11,.0f} | "
            f"{s_is['pf']:>5.2f} {s_oos['pf']:>6.2f}"
        )

    print("=" * 130)

    payload = {
        "source": "Fyers API v3 (100% pure Fyers 1m + 1D warmup)",
        "universe_size": len(syms),
        "sessions_scanned": total_sessions,
        "from_date": all_dates_sorted[0],
        "to_date": all_dates_sorted[-1],
        "target_n": TARGET_N,
        "friction_pct": MIS_COST * 100.0,
        "capital_per_trade": CAP,
        "r_definition": "R = Net PnL / (Capital * |entry - sl| / entry)",
        "summary": summary,
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"\nSaved N=300 report to {OUT_JSON}", flush=True)


if __name__ == "__main__":
    main()
