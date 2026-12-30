# backend_py/engine/yahoo_engine.py
"""Yahoo Finance live data fallback (no login needed).

Last-resort feed for live candles and quotes when both brokers (Fyers and Angel One)
return nothing or are rate-limited. Output shapes match angel_engine so callers do
not need any branch for this provider.
"""

import datetime
import threading
import time
from typing import Any, Dict, List

import requests

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
SPARK_URL = "https://query1.finance.yahoo.com/v7/finance/spark"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

_INDEX_TICKERS = {
    "NIFTY": "^NSEI",
    "NIFTY50": "^NSEI",
    "NIFTY 50": "^NSEI",
    "BANKNIFTY": "^NSEBANK",
    "NIFTY BANK": "^NSEBANK",
    "FINNIFTY": "^NSEFIN",
    "MIDCPNIFTY": "^NSEMDCP50",
    "SENSEX": "^BSESN",
}


def to_yahoo_symbol(symbol: str) -> str:
    clean = str(symbol or "").strip().upper()
    if clean in _INDEX_TICKERS:
        return _INDEX_TICKERS[clean]
    if clean.startswith("^"):
        return clean
    if clean.startswith("NSE:"):
        clean = clean[4:]
    elif clean.startswith("BSE:"):
        clean = clean[4:]
    if clean.endswith(".NS") or clean.endswith(".BO"):
        return clean
    if clean.endswith("-EQ"):
        clean = clean[:-3]
    if clean.endswith(".NS"):
        return clean
    return f"{clean}.NS"


def _to_yahoo_interval(interval: str) -> str:
    iv = str(interval or "1m").strip().lower()
    mapping = {
        "1m": "1m", "1min": "1m", "1minute": "1m", "one_minute": "1m",
        "3m": "1m", "3min": "1m", "3minute": "1m", "three_minute": "1m",
        "5m": "5m", "5min": "5m", "5minute": "5m", "five_minute": "5m",
        "10m": "5m", "10min": "5m", "10minute": "5m", "ten_minute": "5m",
        "15m": "15m", "15min": "15m", "15minute": "15m", "fifteen_minute": "15m",
        "30m": "30m", "30min": "30m", "30minute": "30m", "thirty_minute": "30m",
        "60m": "60m", "60min": "60m", "60minute": "60m", "1h": "60m", "one_hour": "60m",
        "1d": "1d", "day": "1d", "daily": "1d", "one_day": "1d", "d": "1d",
    }
    return mapping.get(iv, "1m")


class YahooEngine:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cache: Dict[Any, Any] = {}
        self._last_call = 0.0
        self._backoff_until = 0.0
        self._quote_cache: Dict[str, Any] = {}

    def is_connected(self) -> bool:
        return True

    def _throttle(self, gap: float = 0.05) -> None:
        with self._lock:
            wait = gap - (time.time() - self._last_call)
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.time()

    def get_historical_candles(
        self,
        symbol: str,
        from_date: str,
        to_date: str,
        interval: str = "1m",
    ) -> List[Dict[str, Any]]:
        """Historical bars in angel_engine shape: [{date, open, high, low, close, volume}]."""
        if time.time() < self._backoff_until:
            return []
        ticker = to_yahoo_symbol(symbol)
        y_iv = _to_yahoo_interval(interval)
        d_from = str(from_date)[:10]
        d_to = str(to_date)[:10]
        if not d_from or not d_to:
            return []
        # Yahoo range limits: 1m needs period1 inside the last 7 days; intraday 60 days.
        try:
            dt_from = datetime.date.fromisoformat(d_from)
            dt_to = datetime.date.fromisoformat(d_to)
        except Exception:
            return []
        if y_iv == "1m" and (dt_to - dt_from).days > 6:
            dt_from = dt_to - datetime.timedelta(days=6)
        elif y_iv != "1d" and (dt_to - dt_from).days > 59:
            dt_from = dt_to - datetime.timedelta(days=59)

        ckey = (ticker, y_iv, dt_from.isoformat(), dt_to.isoformat())
        ttl = 120.0 if y_iv == "1d" else 8.0
        with self._lock:
            hit = self._cache.get(ckey)
            if hit and (time.time() - hit[0]) < ttl:
                return [dict(x) for x in hit[1]]

        p1 = int(datetime.datetime.combine(dt_from, datetime.time(0, 0), tzinfo=IST).timestamp())
        p2 = int(datetime.datetime.combine(dt_to + datetime.timedelta(days=1), datetime.time(0, 0), tzinfo=IST).timestamp())
        self._throttle(0.05)
        try:
            resp = requests.get(
                CHART_URL.format(ticker=ticker),
                params={
                    "period1": p1,
                    "period2": p2,
                    "interval": y_iv,
                    "includePrePost": "false",
                    "events": "div,splits",
                },
                headers=HEADERS,
                timeout=8.0,
            )
            if resp.status_code == 429:
                self._backoff_until = time.time() + 10.0
                return []
            if resp.status_code != 200:
                return []
            data = resp.json()
        except Exception:
            return []

        try:
            result = ((data.get("chart") or {}).get("result") or [None])[0]
            if not result:
                return []
            stamps = result.get("timestamp") or []
            q = (((result.get("indicators") or {}).get("quote") or [{}])[0]) or {}
            opens = q.get("open") or []
            highs = q.get("high") or []
            lows = q.get("low") or []
            closes = q.get("close") or []
            vols = q.get("volume") or []
            out: List[Dict[str, Any]] = []
            for i, ts in enumerate(stamps):
                if i >= len(closes):
                    break
                o = opens[i] if i < len(opens) else None
                h = highs[i] if i < len(highs) else None
                l = lows[i] if i < len(lows) else None
                c = closes[i]
                v = vols[i] if i < len(vols) else None
                if c is None or o is None or h is None or l is None:
                    continue
                if float(c) <= 0 or float(o) <= 0 or float(h) <= 0 or float(l) <= 0:
                    continue
                dt = datetime.datetime.fromtimestamp(int(ts), tz=IST)
                d_str = dt.strftime("%Y-%m-%d")
                if d_str < dt_from.isoformat() or d_str > dt_to.isoformat():
                    continue
                if y_iv != "1d":
                    hm = dt.strftime("%H:%M")
                    if hm < "09:15" or hm > "15:30":
                        continue
                out.append({
                    "date": dt.isoformat(),
                    "open": float(o),
                    "high": float(h),
                    "low": float(l),
                    "close": float(c),
                    "volume": int(v or 0),
                })
        except Exception:
            return []

        if out:
            with self._lock:
                self._cache[ckey] = (time.time(), out)
                if len(self._cache) > 400:
                    for stale in list(self._cache)[:100]:
                        self._cache.pop(stale, None)
        return [dict(x) for x in out]

    def get_quotes(self, symbols: List[str]) -> Dict[str, Dict[str, Any]]:
        """Live quotes in angel_engine style, merged from Yahoo spark batches."""
        clean_syms: List[str] = []
        for s in symbols or []:
            c = str(s or "").strip().upper()
            c = c.replace("NSE:", "").replace("BSE:", "").replace("-EQ", "")
            if c.endswith(".NS"):
                c = c[:-3]
            if c and c not in clean_syms:
                clean_syms.append(c)
        if not clean_syms or time.time() < self._backoff_until:
            return {}
        out: Dict[str, Dict[str, Any]] = {}
        missing: List[str] = []
        now_t = time.time()
        for s in clean_syms:
            hit = self._quote_cache.get(s)
            if hit and (now_t - hit[0]) < 8.0:
                out[s] = hit[1]
            else:
                missing.append(s)
        if not missing:
            return out
        for i in range(0, len(missing), 80):
            batch = missing[i:i + 80]
            tickers = [to_yahoo_symbol(s) for s in batch]
            self._throttle(0.05)
            try:
                resp = requests.get(
                    SPARK_URL,
                    params={"symbols": ",".join(tickers), "range": "1d", "interval": "5m"},
                    headers=HEADERS,
                    timeout=8.0,
                )
                if resp.status_code == 429:
                    self._backoff_until = time.time() + 10.0
                    break
                if resp.status_code != 200:
                    continue
                data = resp.json()
            except Exception:
                continue
            results = ((data.get("spark") or {}).get("result") or [])
            for item in results:
                try:
                    tk = str(item.get("symbol") or "")
                    clean = tk.replace("NSE:", "").replace("-EQ", "")
                    if clean.endswith(".NS"):
                        clean = clean[:-3]
                    if clean not in batch and tk not in tickers:
                        continue
                    resp_list = item.get("response") or []
                    if not resp_list:
                        continue
                    r0 = resp_list[0] or {}
                    meta = r0.get("meta") or {}
                    ltp = float(meta.get("regularMarketPrice") or 0.0)
                    prev = float(meta.get("chartPreviousClose") or meta.get("previousClose") or 0.0)
                    hi = float(meta.get("regularMarketDayHigh") or 0.0)
                    lo = float(meta.get("regularMarketDayLow") or 0.0)
                    vol = float(meta.get("regularMarketVolume") or 0.0)
                    day_open = 0.0
                    try:
                        q = (((r0.get("indicators") or {}).get("quote") or [{}])[0]) or {}
                        opens = q.get("open") or []
                        for op in opens:
                            if op is not None and float(op) > 0:
                                day_open = float(op)
                                break
                    except Exception:
                        pass
                    if ltp <= 0:
                        ltp = float(meta.get("fulldayPrice") or 0.0)
                    if ltp <= 0:
                        continue
                    chg = round(ltp - prev, 2) if prev > 0 else 0.0
                    pct_meta = meta.get("regularMarketChangePercent")
                    if pct_meta is not None:
                        pct = round(float(pct_meta), 2)
                    else:
                        pct = round((chg / prev * 100.0), 2) if prev > 0 else 0.0
                    quote = {
                        "symbol": clean,
                        "token": "",
                        "ltp": ltp,
                        "open": day_open,
                        "high": hi,
                        "low": lo,
                        "close": prev,
                        "vwap": 0.0,
                        "change": chg,
                        "changePercent": pct,
                        "volume": int(vol),
                        "exchange": "NSE",
                        "source": "yahoo",
                        "broker": "yahoo",
                    }
                    out[clean] = quote
                    self._quote_cache[clean] = (now_t, quote)
                except Exception:
                    continue
        if len(self._quote_cache) > 3000:
            for stale in list(self._quote_cache)[:500]:
                self._quote_cache.pop(stale, None)
        return out

    def get_live_quote(self, symbol: str) -> Dict[str, Any]:
        q = self.get_quotes([symbol])
        clean = str(symbol or "").strip().upper().replace("-EQ", "")
        return q.get(clean) or {}


yahoo_engine = YahooEngine()
