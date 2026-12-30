# backend_py/engine/live_data_router.py
"""One live market-data entry point for every strategy.

Order of providers:
  1. Fyers  (fast, connected when the Fyers session is saved)
  2. Angel One (connected when the SmartAPI session is active)
  3. Yahoo Finance (no login; last fallback)

Quotes are split across both connected brokers in parallel, so Angel One and Fyers
share the universe scan at the same time. Each half falls back to the other broker,
then to Yahoo. Candles try Fyers first, then Angel One, then Yahoo.

Output shapes match angel_engine:
  candles: list of {date, open, high, low, close, volume}
  quotes:  dict[symbol] -> {symbol, ltp, open, high, low, close, vwap, change,
                            changePercent, volume, exchange, source, broker}
Strategy logic is not touched here.
"""

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional

from backend_py.engine.angel_engine import angel_engine
from backend_py.engine.fyers_engine import fyers_engine
from backend_py.engine.yahoo_engine import yahoo_engine

_LOCK = threading.Lock()
_RR = [0]
_ROUTER_QUOTE_CACHE: Dict[str, Any] = {}
_LAST_LOG: Dict[str, float] = {}


def _log_once(key: str, msg: str, every: float = 30.0) -> None:
    now_t = time.time()
    with _LOCK:
        if now_t - _LAST_LOG.get(key, 0.0) < every:
            return
        _LAST_LOG[key] = now_t
    print(msg, flush=True)


def _clean(sym: Any) -> str:
    s = str(sym or "").strip().upper()
    if s.startswith("NSE:"):
        s = s[4:]
    elif s.startswith("BSE:"):
        s = s[4:]
    s = s.replace("-EQ", "")
    if s.endswith(".NS"):
        s = s[:-3]
    return s


def _fyers_ok() -> bool:
    try:
        return bool(fyers_engine and fyers_engine.is_connected())
    except Exception:
        return False


def _angel_ok() -> bool:
    try:
        return bool(angel_engine and (angel_engine.is_connected() or angel_engine.authenticate()))
    except Exception:
        return False


def provider_status() -> Dict[str, Any]:
    return {
        "fyers": _fyers_ok(),
        "angel": _angel_ok(),
        "yahoo": True,
        "quote_cache": len(_ROUTER_QUOTE_CACHE),
    }


def _norm_quote(sym: str, q: Dict[str, Any], source: str) -> Dict[str, Any]:
    ltp = float(q.get("ltp") or 0.0)
    prev = float(q.get("close") or 0.0)
    chg = q.get("change")
    if chg is None:
        chg = round(ltp - prev, 2) if prev > 0 else 0.0
    pct = q.get("changePercent")
    if pct is None:
        pct = round((float(chg) / prev * 100.0), 2) if prev > 0 else 0.0
    return {
        "symbol": sym,
        "token": q.get("token") or "",
        "ltp": ltp,
        "open": float(q.get("open") or 0.0),
        "high": float(q.get("high") or 0.0),
        "low": float(q.get("low") or 0.0),
        "close": prev,
        "vwap": float(q.get("vwap") or 0.0),
        "change": float(chg),
        "changePercent": float(pct),
        "volume": int(float(q.get("volume") or 0.0)),
        "exchange": q.get("exchange") or "NSE",
        "source": q.get("source") or source,
        "broker": q.get("broker") or source,
    }


def _quotes_fyers(syms: List[str]) -> Dict[str, Dict[str, Any]]:
    try:
        raw = fyers_engine.get_quotes(syms) or {}
        return {_clean(k): _norm_quote(_clean(k), v, "fyers") for k, v in raw.items() if v and float(v.get("ltp") or 0) > 0}
    except Exception:
        return {}


def _quotes_angel(syms: List[str], max_age_seconds: float) -> Dict[str, Dict[str, Any]]:
    try:
        raw = angel_engine.get_quotes(syms, max_age_seconds=max_age_seconds) or {}
        return {_clean(k): _norm_quote(_clean(k), v, "angelone") for k, v in raw.items() if v and float(v.get("ltp") or 0) > 0}
    except Exception:
        return {}


def _quotes_yahoo(syms: List[str]) -> Dict[str, Dict[str, Any]]:
    try:
        raw = yahoo_engine.get_quotes(syms) or {}
        return {_clean(k): _norm_quote(_clean(k), v, "yahoo") for k, v in raw.items() if v and float(v.get("ltp") or 0) > 0}
    except Exception:
        return {}


def get_quotes(symbols: List[str], max_age_seconds: float = 15.0) -> Dict[str, Dict[str, Any]]:
    """Live quotes for a symbol list. Both brokers work in parallel, Yahoo last."""
    if not symbols:
        return {}
    clean_syms: List[str] = []
    for s in symbols:
        c = _clean(s)
        if c and c not in clean_syms:
            clean_syms.append(c)

    now_t = time.time()
    ttl = max(2.0, float(max_age_seconds or 15.0))
    out: Dict[str, Dict[str, Any]] = {}
    missing: List[str] = []
    with _LOCK:
        for s in clean_syms:
            hit = _ROUTER_QUOTE_CACHE.get(s)
            if hit and (now_t - hit[0]) < ttl:
                out[s] = hit[1]
            else:
                missing.append(s)
    if not missing:
        return out

    fy = _fyers_ok()
    ag = _angel_ok()
    remaining = list(missing)

    # Split the universe across both brokers so they scan at the same time.
    if fy and ag and len(remaining) >= 2:
        half = len(remaining) // 2
        fy_part = remaining[0::2]
        ag_part = remaining[1::2]
        with ThreadPoolExecutor(max_workers=2) as ex:
            f_fy = ex.submit(_quotes_fyers, fy_part)
            f_ag = ex.submit(_quotes_angel, ag_part, max_age_seconds)
            res_fy = f_fy.result()
            res_ag = f_ag.result()
        out.update(res_fy)
        out.update(res_ag)
        remaining = [s for s in missing if s not in out]
        # Each broker fills the other's gaps before Yahoo is used.
        if remaining:
            try:
                out.update({k: v for k, v in _quotes_fyers(remaining).items() if k not in out})
            except Exception:
                pass
        remaining = [s for s in missing if s not in out]
        if remaining:
            out.update({k: v for k, v in _quotes_angel(remaining, 0.0).items() if k not in out})
    elif fy:
        out.update(_quotes_fyers(remaining))
        remaining = [s for s in missing if s not in out]
        if remaining:
            out.update({k: v for k, v in _quotes_angel(remaining, max_age_seconds).items() if k not in out})
    elif ag:
        out.update(_quotes_angel(remaining, max_age_seconds))
        remaining = [s for s in missing if s not in out]
    else:
        remaining = list(missing)

    remaining = [s for s in missing if s not in out]
    if remaining:
        y = _quotes_yahoo(remaining)
        if y:
            _log_once("quotes_yahoo", f"[LiveDataRouter] Yahoo quotes filled {len(y)}/{len(remaining)} symbols", 30.0)
            out.update({k: v for k, v in y.items() if k not in out})

    if not out and missing:
        _log_once("quotes_all_fail", f"[LiveDataRouter] all quote providers failed for {len(missing)} symbols", 30.0)

    stamp = time.time()
    with _LOCK:
        for s, q in out.items():
            _ROUTER_QUOTE_CACHE[s] = (stamp, q)
        if len(_ROUTER_QUOTE_CACHE) > 4000:
            for stale in list(_ROUTER_QUOTE_CACHE)[:800]:
                _ROUTER_QUOTE_CACHE.pop(stale, None)
    return out


def get_live_quote(symbol: str) -> Dict[str, Any]:
    q = get_quotes([symbol], max_age_seconds=5.0)
    return q.get(_clean(symbol)) or {}


def _candles_fyers(symbol: str, from_date: str, to_date: str, interval: str) -> List[Dict[str, Any]]:
    try:
        return fyers_engine.get_historical_candles(symbol, from_date, to_date, interval=interval) or []
    except Exception:
        return []


def _candles_angel(symbol: str, from_date: str, to_date: str, interval: str) -> List[Dict[str, Any]]:
    try:
        return angel_engine.get_historical_candles(symbol, from_date, to_date, interval=interval) or []
    except Exception:
        return []


def _candles_yahoo(symbol: str, from_date: str, to_date: str, interval: str) -> List[Dict[str, Any]]:
    try:
        return yahoo_engine.get_historical_candles(symbol, from_date, to_date, interval=interval) or []
    except Exception:
        return []


def get_historical_candles(
    symbol: str,
    from_date: str,
    to_date: str,
    interval: str = "1m",
    alternate: bool = False,
) -> List[Dict[str, Any]]:
    """Candles from Fyers, then Angel One, then Yahoo Finance.

    alternate=True rotates the first broker for background bulk prefetch, so both
    brokers share that work. Time-critical calls keep Fyers first (fast, no 3.35 s gap).
    """
    if not symbol:
        return []
    fy = _fyers_ok()
    ag = _angel_ok()
    order: List[str] = []
    if alternate and fy and ag:
        with _LOCK:
            _RR[0] += 1
            first_fy = (_RR[0] % 2) == 0
        order = ["fyers", "angel"] if first_fy else ["angel", "fyers"]
    else:
        if fy:
            order.append("fyers")
        if ag:
            order.append("angel")

    for prov in order:
        bars = (_candles_fyers if prov == "fyers" else _candles_angel)(symbol, from_date, to_date, interval)
        if bars:
            return bars

    bars = _candles_yahoo(symbol, from_date, to_date, interval)
    if bars:
        _log_once(f"candles_yahoo_{symbol[:1]}", f"[LiveDataRouter] Yahoo candles fallback used for {symbol} {interval}", 30.0)
        return bars
    if order:
        _log_once("candles_all_fail", f"[LiveDataRouter] all candle providers failed for {symbol} {interval}", 30.0)
    return []
