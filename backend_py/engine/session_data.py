"""Real session data for Money Flow and Sector Map.

Both pages used to be generated from invented numbers. This module derives
everything from the stored NSE bhavcopy panel (open/high/low/close, traded
quantity, turnover and delivery quantity/percentage per symbol per session)
and the real symbol -> sector classification in market_engine.

What is real here:
  * traded value, price change, volume and delivery share for the last session
  * trading pace = volume / average volume of the previous 20 sessions
  * sector aggregates, breadth and multi-period returns
  * the NIFTY 50 benchmark, as the equal-weight return of its constituents

What cannot be real without an intraday tick feed:
  * buyer-initiated vs seller-initiated share of individual trades
    -> `delivery_share` is exposed instead and labelled as such
  * 5-minute intraday bars for the stock card
"""

import os
import threading
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PANEL_PATH = os.path.join(BASE_DIR, "data", "scanner_backtest_panel.parquet")
FRAME_CACHE = os.path.join(BASE_DIR, "data", "scanner_frame_cache.parquet")

PERIODS = {"t": 1, "w": 5, "m": 21, "q": 63}

_LOCK = threading.Lock()
_CACHE: Dict[str, Any] = {"key": None, "data": None}


def _sector_map() -> Dict[str, str]:
    """symbol -> NSE sector name, from the real industry classification."""
    try:
        from backend_py.engine import market_engine
        engine = market_engine.MarketEngine.get_instance()
        if engine.sector_map:
            return dict(engine.sector_map)
    except Exception:
        pass
    return {}


def _benchmark_members() -> List[str]:
    path = os.path.join(BASE_DIR, "data", "ind_nifty50list.csv")
    try:
        return [str(s).strip().upper() for s in pd.read_csv(path)["Symbol"].tolist()]
    except Exception:
        return []


def _load() -> Dict[str, Any]:
    panel_mtime = os.path.getmtime(PANEL_PATH) if os.path.exists(PANEL_PATH) else 0
    with _LOCK:
        if _CACHE["key"] == panel_mtime and _CACHE["data"]:
            return _CACHE["data"]

        if os.path.exists(FRAME_CACHE):
            df = pd.read_parquet(FRAME_CACHE, columns=[
                "SYMBOL", "DATE_INT", "PREV_CLOSE", "CLOSE_PRICE",
                "TTL_TRD_QNTY", "DELIV_QTY", "DELIV_PER", "TURNOVER_LACS"])
        else:
            df = pd.read_parquet(PANEL_PATH, columns=[
                "SYMBOL", "DATE_INT", "PREV_CLOSE", "CLOSE_PRICE",
                "TTL_TRD_QNTY", "DELIV_QTY", "DELIV_PER", "TURNOVER_LACS"])

        df = df.sort_values(["SYMBOL", "DATE_INT"]).reset_index(drop=True)
        df["ret"] = (df["CLOSE_PRICE"] / df["PREV_CLOSE"].replace(0, np.nan) - 1) * 100
        df["turnover_cr"] = df["TURNOVER_LACS"] / 100.0
        df["avg20_vol"] = (df.groupby("SYMBOL", sort=False)["TTL_TRD_QNTY"]
                             .transform(lambda s: s.shift(1).rolling(20, min_periods=5).mean()))
        df["pace"] = df["TTL_TRD_QNTY"] / df["avg20_vol"].replace(0, np.nan)

        closes = df.pivot(index="DATE_INT", columns="SYMBOL", values="CLOSE_PRICE").sort_index()
        sessions = [int(d) for d in closes.index.tolist()]
        sectors = _sector_map()
        bench = [s for s in _benchmark_members() if s in closes.columns]
        bench_ret = closes[bench].pct_change().mean(axis=1) * 100 if bench else closes.pct_change().mean(axis=1) * 100

        data = {"df": df, "closes": closes, "sessions": sessions,
                "sectors": sectors, "bench_ret": bench_ret, "bench_syms": bench,
                "symbols": list(closes.columns)}
        _CACHE.update({"key": panel_mtime, "data": data})
        return data


def _ret_since(closes: pd.DataFrame, days: int) -> pd.Series:
    """Simple return over the last `days` sessions, per symbol (percent)."""
    if len(closes) <= days:
        return pd.Series(0.0, index=closes.columns)
    last = closes.iloc[-1]
    past = closes.iloc[-1 - days]
    return (last / past.replace(0, np.nan) - 1) * 100


def snapshot() -> Dict[str, Any]:
    """Last session per-stock metrics plus sector roll-ups and benchmark returns."""
    d = _load()
    df, closes, sessions = d["df"], d["closes"], d["sessions"]
    last = int(sessions[-1])
    day = df[df["DATE_INT"] == last]

    period_rets = {p: _ret_since(closes, n).to_dict() for p, n in PERIODS.items()}
    bench = {"t": 0.0, "w": 0.0, "m": 0.0, "q": 0.0}
    br = d["bench_ret"]
    bench["t"] = round(float(br.iloc[-1]), 2) if len(br) > 1 else 0.0
    for p, n in PERIODS.items():
        if p == "t" or len(br) <= n:
            continue
        cum = float((1 + br.iloc[-n:] / 100).prod() - 1) * 100
        bench[p] = round(cum, 2)

    sec_map = d["sectors"]
    stocks: Dict[str, Dict[str, Any]] = {}
    for row in day.itertuples(index=False):
        sym = str(row.SYMBOL).upper()
        close = float(row.CLOSE_PRICE or 0)
        if close <= 0:
            continue
        turnover = float(row.turnover_cr or 0)
        if turnover <= 0:
            continue
        deliv = float(row.DELIV_PER) if pd.notna(row.DELIV_PER) else 0.0
        pace = float(row.pace) if pd.notna(row.pace) else 1.0
        stocks[sym] = {
            "sym": sym,
            "sector": sec_map.get(sym) or "NIFTY 500",
            "close": round(close, 2),
            "chg": round(float(row.ret if pd.notna(row.ret) else 0.0), 2),
            "turnover_cr": round(turnover, 2),
            "volume": int(row.TTL_TRD_QNTY or 0),
            "deliv_pct": round(deliv, 1),
            "pace": round(pace, 2),
            "rets": {p: round(float(period_rets[p].get(sym, 0.0) or 0.0), 2) for p in PERIODS},
        }

    # sector roll-up, turnover weighted
    by_sector: Dict[str, List[Dict[str, Any]]] = {}
    for s in stocks.values():
        by_sector.setdefault(s["sector"], []).append(s)

    sectors = []
    for name, members in by_sector.items():
        total_v = sum(m["turnover_cr"] for m in members)
        if total_v <= 0:
            continue
        # equal-weighted stock averages: same-day turnover weighting would let
        # today's move pick its own weight (look-ahead)
        n = len(members)
        ups = sum(1 for m in members if m["chg"] > 0)
        sectors.append({
            "id": name,
            "name": name.replace("NIFTY ", ""),
            "full": name,
            "n": n,
            "v": round(total_v, 1),
            "p": round(sum(m["chg"] for m in members) / n, 2),
            "b": round(sum(m["deliv_pct"] for m in members) / n, 1),
            "pace": round(sum(m["pace"] for m in members) / n, 2),
            "breadth": {"up": ups, "down": n - ups},
            "rets": {p: round(sum(m["rets"][p] for m in members) / n, 2)
                     for p in PERIODS},
            "top": sorted(members, key=lambda m: m["chg"], reverse=True)[:5],
            "worst": sorted(members, key=lambda m: m["chg"])[:5],
            "busiest": sorted(members, key=lambda m: m["turnover_cr"], reverse=True)[:5],
        })
    sectors.sort(key=lambda s: s["v"], reverse=True)

    total_v = sum(s["v"] for s in sectors)
    market = {
        "v": round(total_v, 1),
        "p": round(sum(s["p"] * s["v"] for s in sectors) / max(1e-9, total_v), 2),
        "pace": round(sum(s["pace"] * s["v"] for s in sectors) / max(1e-9, total_v), 2),
        "n": len(stocks),
    }
    return {"session": last, "stocks": stocks, "sectors": sectors,
            "market": market, "bench": bench, "sessions": sessions,
            "bench_syms": d["bench_syms"]}


def history_returns(days: List[int]) -> Dict[int, Dict[str, Any]]:
    """Sector aggregates as of several past sessions (for the sector map snapshots)."""
    d = _load()
    df = d["df"]
    sec_map = d["sectors"]
    out: Dict[int, Dict[str, Any]] = {}
    sessions = d["sessions"]
    for offset in days:
        if offset >= len(sessions):
            offset = len(sessions) - 1
        date = int(sessions[-1 - offset])
        closes_now = d["closes"].iloc[-1 - offset]
        closes_prev = d["closes"].iloc[-1 - offset - 1] if offset + 1 < len(sessions) else closes_now
        chg = (closes_now / closes_prev.replace(0, np.nan) - 1) * 100
        per = {}
        for p, n in PERIODS.items():
            if offset + n < len(sessions):
                past = d["closes"].iloc[-1 - offset - n]
                per[p] = ((closes_now / past.replace(0, np.nan) - 1) * 100).fillna(0)
            else:
                per[p] = pd.Series(0.0, index=d["closes"].columns)
        day = df[df["DATE_INT"] == date].set_index("SYMBOL")
        agg: Dict[str, Dict[str, Any]] = {}
        for sym, row in day.iterrows():
            sector = sec_map.get(str(sym).upper()) or "NIFTY 500"
            v = float(row.get("turnover_cr") or 0)
            if v <= 0:
                continue
            slot = agg.setdefault(sector, {"v": 0.0, "p": 0.0, "n": 0,
                                           "t": 0.0, "w": 0.0, "m": 0.0, "q": 0.0,
                                           "c_up": 0})
            c = float(chg.get(sym, 0) or 0)
            slot["v"] += v
            slot["p"] += c
            slot["n"] += 1
            slot["c_up"] += 1 if c > 0 else 0
            for p in PERIODS:
                slot[p] += float(per[p].get(sym, 0) or 0)
        for sector, slot in agg.items():
            count = max(1, slot["n"])
            for key in ("p", "t", "w", "m", "q"):
                slot[key] = round(slot[key] / count, 2)
            slot["v"] = round(slot["v"], 1)
        out[offset] = {"date": date, "sectors": agg}
    return out


def benchmark_series() -> Dict[int, Dict[str, Any]]:
    """Benchmark returns as of several past sessions, for the sector map snapshot line."""
    d = _load()
    br = d["bench_ret"]
    sessions = d["sessions"]
    out = {}
    for offset in (0, 5, 10):
        if offset >= len(sessions):
            continue
        t = round(float(br.iloc[-1 - offset]), 2) if len(br) > 1 + offset else 0.0
        per = {"t": t}
        for p, n in PERIODS.items():
            if p == "t":
                continue
            if offset + n < len(br):
                per[p] = round(float((1 + br.iloc[-1 - offset - n:-offset or None] / 100).prod() - 1) * 100, 2)
            else:
                per[p] = 0.0
        out[offset] = per
    return out
