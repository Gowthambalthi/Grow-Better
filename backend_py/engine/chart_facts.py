"""Chart facts computed from real daily bars.

The chart side panels used to be invented: EMA = price x 0.985, RSI switched
between 44.2 and 62.5 by the day's sign, pivots = price x 0.995, delivery came
from a three-row stub and the quarterly table was a fixed set of numbers. This
module computes every technical, pivot, 52-week level and delivery figure from
the stored bhavcopy sessions (or Angel One index candles for indices).

Nothing here invents a value: when a symbol has no stored bars the functions
return `available: False` and empty rows.
"""

import math
import os
import threading
from typing import Any, Dict, List, Optional

import pandas as pd

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PANEL_PATH = os.path.join(BASE_DIR, "data", "scanner_backtest_panel.parquet")

_LOCK = threading.Lock()
_CACHE: Dict[str, Any] = {"key": None, "by_sym": None}


def _panel() -> Dict[str, List[Dict[str, Any]]]:
    mtime = os.path.getmtime(PANEL_PATH) if os.path.exists(PANEL_PATH) else 0
    with _LOCK:
        if _CACHE["key"] == mtime and _CACHE["by_sym"] is not None:
            return _CACHE["by_sym"]
        df = pd.read_parquet(PANEL_PATH, columns=[
            "SYMBOL", "DATE_INT", "OPEN_PRICE", "HIGH_PRICE", "LOW_PRICE",
            "CLOSE_PRICE", "PREV_CLOSE", "TTL_TRD_QNTY", "DELIV_QTY", "DELIV_PER",
        ]).sort_values(["SYMBOL", "DATE_INT"])
        by_sym = {sym: grp.to_dict("records") for sym, grp in df.groupby("SYMBOL")}
        _CACHE.update({"key": mtime, "by_sym": by_sym})
        return by_sym


def _bar(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "date": str(int(row["DATE_INT"])),
        "open": float(row.get("OPEN_PRICE") or 0),
        "high": float(row.get("HIGH_PRICE") or 0),
        "low": float(row.get("LOW_PRICE") or 0),
        "close": float(row.get("CLOSE_PRICE") or 0),
        "prevClose": float(row.get("PREV_CLOSE") or 0),
        "volume": float(row.get("TTL_TRD_QNTY") or 0),
        "delivQty": float(row.get("DELIV_QTY") or 0),
        "delivPct": float(row.get("DELIV_PER") or 0),
    }


def _angel_bars(sym: str, interval: str = "day", days: int = 400) -> List[Dict[str, Any]]:
    try:
        import datetime as _dt
        from backend_py.engine.angel_engine import angel_engine
        if not angel_engine.is_connected():
            return []
        today = _dt.date.today()
        start = (today - _dt.timedelta(days=days)).isoformat()
        # index candles are supported by token name; equities use cash candles
        candles = angel_engine.get_historical_candles(sym, start, today.isoformat(), interval)
        out = []
        for c in candles or []:
            out.append({
                "date": str(c.get("date", ""))[:10].replace("-", ""),
                "open": float(c.get("open") or 0),
                "high": float(c.get("high") or 0),
                "low": float(c.get("low") or 0),
                "close": float(c.get("close") or 0),
                "prevClose": 0.0,
                "volume": float(c.get("volume") or 0),
                "delivQty": 0.0,
                "delivPct": 0.0,
            })
        return [b for b in out if b["close"] > 0]
    except Exception:
        return []


ALIASES = {"NIFTY 50": "NIFTY", "NIFTY BANK": "BANKNIFTY", "BANK NIFTY": "BANKNIFTY"}


def bars(sym: str, limit: int = 400, interval: str = "day") -> List[Dict[str, Any]]:
    sym = (sym or "").strip().upper()
    sym = ALIASES.get(sym, sym)
    if interval in ("day", "daily", "1d"):
        rows = _panel().get(sym) or []
        if rows:
            return [_bar(r) for r in rows[-limit:]]
    mapped = {"day": "ONE_DAY", "daily": "ONE_DAY", "60minute": "ONE_HOUR",
              "1hour": "ONE_HOUR", "15minute": "FIFTEEN_MINUTE",
              "5minute": "FIVE_MINUTE"}.get(interval, interval)
    return _angel_bars(sym, mapped, 400 if mapped == "ONE_DAY" else 30)


# ------------------------------------------------------------------ helpers

def _ema(values: List[float], n: int) -> List[float]:
    if not values:
        return []
    k = 2.0 / (n + 1)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def _rsi(closes: List[float], n: int = 14) -> Optional[float]:
    if len(closes) < n + 1:
        return None
    gains, losses = [], []
    for a, b in zip(closes[-n - 1:], closes[-n:]):
        d = b - a
        gains.append(max(d, 0.0))
        losses.append(max(-d, 0.0))
    ag, al = sum(gains) / n, sum(losses) / n
    if al == 0:
        return 100.0
    rs = ag / al
    return round(100.0 - 100.0 / (1.0 + rs), 2)


def _macd(closes: List[float]):
    if len(closes) < 35:
        return None, None, None
    e12, e26 = _ema(closes, 12), _ema(closes, 26)
    line = [a - b for a, b in zip(e12, e26)]
    sig = _ema(line, 9)
    return round(line[-1], 2), round(sig[-1], 2), round(line[-1] - sig[-1], 2)


def _atr(highs, lows, closes, n: int = 14) -> List[float]:
    tr = []
    for i in range(len(closes)):
        if i == 0:
            tr.append(highs[i] - lows[i])
        else:
            tr.append(max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]),
                          abs(lows[i] - closes[i - 1])))
    return _ema(tr, n)


def _supertrend(highs, lows, closes, n: int = 10, mult: float = 3.0):
    if len(closes) < n + 2:
        return None, None
    atr = _atr(highs, lows, closes, n)
    final_upper = None
    final_lower = None
    trend_up = True
    for i in range(1, len(closes)):
        hl2 = (highs[i] + lows[i]) / 2.0
        upper = hl2 + mult * atr[i]
        lower = hl2 - mult * atr[i]
        if final_upper is None:
            final_upper, final_lower = upper, lower
        else:
            final_upper = min(upper, final_upper) if closes[i - 1] <= final_upper else upper
            final_lower = max(lower, final_lower) if closes[i - 1] >= final_lower else lower
        if closes[i] > final_upper:
            trend_up = True
        elif closes[i] < final_lower:
            trend_up = False
    line = final_lower if trend_up else final_upper
    return round(line, 2) if line is not None else None, trend_up


def _stoch(highs, lows, closes, n: int = 14, smooth: int = 3):
    if len(closes) < n + smooth:
        return None, None
    ks = []
    for i in range(n - 1, len(closes)):
        hh = max(highs[i - n + 1:i + 1])
        ll = min(lows[i - n + 1:i + 1])
        ks.append(50.0 if hh == ll else (closes[i] - ll) / (hh - ll) * 100.0)
    k = ks[-1]
    d = sum(ks[-smooth:]) / smooth
    return round(k, 2), round(d, 2)


def _pivots(bar: Dict[str, Any]) -> Dict[str, float]:
    h, l, c = bar["high"], bar["low"], bar["close"]
    p = (h + l + c) / 3.0
    rng = h - l
    return {
        "p": round(p, 2),
        "r1": round(2 * p - l, 2),
        "r2": round(p + rng, 2),
        "r3": round(h + 2 * (p - l), 2),
        "s1": round(2 * p - h, 2),
        "s2": round(p - rng, 2),
        "s3": round(l - 2 * (h - p), 2),
    }


def _camarilla(bar: Dict[str, Any]) -> Dict[str, float]:
    h, l, c = bar["high"], bar["low"], bar["close"]
    rng = h - l
    return {
        "h3": round(c + rng * 1.1 / 4, 2),
        "h4": round(c + rng * 1.1 / 2, 2),
        "l3": round(c - rng * 1.1 / 4, 2),
        "l4": round(c - rng * 1.1 / 2, 2),
    }


# ------------------------------------------------------------------ public

def technicals(sym: str, interval: str = "day") -> Dict[str, Any]:
    sym = (sym or "").strip().upper()
    bs = bars(sym, 400, interval)
    if len(bs) < 5:
        return {"success": True, "available": False, "symbol": sym,
                "reason": "No stored bars for this symbol."}
    closes = [b["close"] for b in bs]
    highs = [b["high"] for b in bs]
    lows = [b["low"] for b in bs]
    last, prev = bs[-1], bs[-2]
    chg = last["close"] - (last["prevClose"] or prev["close"])
    pct = (chg / (last["prevClose"] or prev["close"]) * 100) if (last["prevClose"] or prev["close"]) else 0.0

    e20, e50, e200 = _ema(closes, 20)[-1], _ema(closes, 50)[-1], _ema(closes, 200)[-1]
    rsi = _rsi(closes)
    macd, macd_sig, macd_hist = _macd(closes)
    st_val, st_up = _supertrend(highs, lows, closes)
    k, d = _stoch(highs, lows, closes)
    mid = sum(closes[-20:]) / 20 if len(closes) >= 20 else closes[-1]
    sd = (sum((c - mid) ** 2 for c in closes[-20:]) / 20) ** 0.5 if len(closes) >= 20 else 0.0
    bb_u, bb_l = mid + 2 * sd, mid - 2 * sd
    piv = _pivots(last)

    signals = [
        last["close"] > e20, e20 > e50, e50 > e200,
        (rsi or 50) > 50, (macd or 0) > (macd_sig or 0),
        last["close"] > mid, bool(st_up),
    ]
    score = round(sum(1 for s in signals if s) / len(signals) * 100)
    sentiment = ("Bullish" if score >= 60 else "Bearish" if score <= 40 else "Neutral")

    ema_signal = lambda v: "BUY" if last["close"] > v else "SELL"
    ind = {
        "ema20": {"value": round(e20, 2), "signal": ema_signal(e20)},
        "ema50": {"value": round(e50, 2), "signal": ema_signal(e50)},
        "ema200": {"value": round(e200, 2), "signal": ema_signal(e200)},
        "superTrend": {"value": st_val, "signal": "BUY" if st_up else "SELL"},
        "rsi": {"value": rsi, "signal": "BULLISH" if (rsi or 0) >= 50 else "BEARISH",
                "status": "Overbought" if (rsi or 0) >= 70 else "Oversold" if (rsi or 0) <= 30 else "Neutral"},
        "macd": {
            "macd": macd, "value": macd, "signal": macd_sig, "histogram": macd_hist,
            "signal_sentiment": "BULLISH" if (macd_hist or 0) >= 0 else "BEARISH",
            "action": "Bullish" if (macd_hist or 0) >= 0 else "Bearish",
        },
        "stochastic": {"k": k, "d": d, "signal": "BULLISH" if (k or 0) >= (d or 0) else "BEARISH"},
        "bollinger": {"upper": round(bb_u, 2), "middle": round(mid, 2),
                      "lower": round(bb_l, 2),
                      "bandwidth": round((bb_u - bb_l) / mid * 100, 2) if mid else None},
        "pivots": {"type": "Classic", **piv},
        "camarilla": _camarilla(last),
        "trend": {"ema20": round(e20, 2), "ema50": round(e50, 2), "ema200": round(e200, 2),
                  "supertrend": st_val,
                  "overall": ("Strong Bullish" if last["close"] > e20 > e50 > e200 else
                              "Weak Bullish" if last["close"] > e20 else
                              "Strong Bearish" if last["close"] < e20 < e50 < e200 else
                              "Weak Bearish")},
        "momentum": {"rsi": {"value": rsi, "signal": "Neutral"},
                     "macd": {"value": macd, "signal": macd_sig, "histogram": macd_hist,
                              "action": "Bullish" if (macd_hist or 0) >= 0 else "Bearish"},
                     "stochastic": {"k": k, "d": d}},
    }
    summary = ("Strong Buy" if score >= 75 else "Buy" if score >= 60 else
               "Sell" if score <= 25 else "Neutral")
    # the indicators above are computed on stored daily closes, but the panel's
    # price block must match the quote the chart header shows during a session
    live_px = None
    try:
        from backend_py.engine.market_engine import MarketEngine
        from backend_py.engine.market_eye_engine import MarketEyeEngine
        if MarketEyeEngine.get_instance().get_market_status().get("isOpen"):
            tick = MarketEngine.get_instance().get_live_stock_tick(sym) or {}
            live_px = float(tick.get("price") or 0) or None
    except Exception:
        live_px = None
    if live_px and last["close"]:
        last_close = float(last["close"])
        cur_px = round(live_px, 2)
        cur_chg = round(live_px - last_close, 2)
        cur_pct = round((live_px / last_close - 1) * 100, 2)
        price_source = "live"
    else:
        cur_px, cur_chg, cur_pct = round(last["close"], 2), round(chg, 2), round(pct, 2)
        price_source = "last_session"
    payload = {
        "symbol": sym, "timeframe": interval,
        "price": {"current": cur_px, "change": cur_chg,
                  "changePercent": cur_pct, "change_percent": cur_pct,
                  "sentiment": sentiment, "volume": int(last["volume"]),
                  "source": price_source},
        "overall_sentiment": sentiment.upper(),
        "summary": summary,
        "score": score,
        "indicators": ind,
        "lastBar": last["date"],
        "indicatorSession": str(last["date"])[:10],
    }
    return {"success": True, "available": True, "symbol": sym,
            "overall_sentiment": sentiment.upper(), "summary": summary,
            "score": score, "indicators": ind, "data": payload, **payload}


def levels(sym: str) -> Dict[str, Any]:
    bs = bars(sym, 260)
    if not bs:
        return {"success": True, "available": False, "symbol": sym,
                "levels": None, "reason": "No stored bars for this symbol."}
    last = bs[-1]
    window = bs[-250:]
    high52 = max(b["high"] for b in window)
    low52 = min(b["low"] for b in window)
    out = {"pivot": _pivots(last)["p"], **_pivots(last),
           "high52": round(high52, 2), "low52": round(low52, 2),
           "camarilla": _camarilla(last),
           "prevClose": round(last["prevClose"] or bs[-2]["close"], 2),
           "session": last["date"]}
    return {"success": True, "available": True, "symbol": sym,
            "levels": out, "basis": "classic pivots from the last stored session; 52w from 250 sessions"}


def delivery_panel(sym: str) -> Dict[str, Any]:
    bs = bars(sym, 60)
    if not bs or bs[-1]["delivPct"] <= 0:
        return {"applicable": True, "available": False,
                "message": "No delivery data for this symbol."}
    rows = [b for b in bs if b["delivPct"] > 0][-12:]
    series = []
    for b in rows:
        prev = b["prevClose"] or b["close"]
        series.append({
            "date": _label(b["date"]),
            "close": round(b["close"], 2),
            "deliveryPct": round(b["delivPct"], 1),
            "changePct": round((b["close"] / prev - 1) * 100, 2) if prev else 0.0,
            "volume": int(b["volume"]),
            "band": _band(b["delivPct"]),
            "direction": "up" if b["close"] >= prev else "down",
        })
    last = rows[-1]
    recent = rows[-20:]
    pcts = [r["delivPct"] for r in recent]
    median = sorted(pcts)[len(pcts) // 2] if pcts else 0.0
    last3 = [r["delivPct"] for r in rows[-3:]]
    avg3 = sum(last3) / len(last3) if last3 else 0.0
    up = [r["delivPct"] for r in recent if r["close"] >= (r["prevClose"] or r["close"])]
    down = [r["delivPct"] for r in recent if r["close"] < (r["prevClose"] or r["close"])]
    up_avg = round(sum(up) / len(up), 1) if up else None
    down_avg = round(sum(down) / len(down), 1) if down else None
    window = recent
    r_low = round(min(r["close"] for r in window), 2)
    r_high = round(max(r["close"] for r in window), 2)
    price_up = rows[-1]["close"] > rows[-3]["close"] if len(rows) >= 3 else False
    if avg3 >= median + 4 and price_up:
        regime = "ACCUMULATION"
    elif avg3 >= median + 4 and not price_up:
        regime = "DISTRIBUTION"
    else:
        regime = "NEUTRAL"
    return {
        "applicable": True,
        "available": True,
        "lastSession": {
            "date": _iso(last["date"]),
            "deliveryPct": round(last["delivPct"], 1),
            "band": _band(last["delivPct"]),
            "deliveredQty": int(last["delivQty"]),
            "tradedQty": int(last["volume"]),
        },
        "analysis": {
            "series": series,
            "stats": {
                "mean": round(sum(pcts) / len(pcts), 1),
                "max": round(max(pcts), 1),
                "min": round(min(pcts), 1),
                "latestBand": _band(last["delivPct"]),
                "avgDeliveryUpDays": up_avg,
                "avgDeliveryDownDays": down_avg,
                "deliveryAsymmetryPts": (round((down_avg or 0) - (up_avg or 0), 1)
                                         if up_avg is not None and down_avg is not None else 0),
                "rangeLow": r_low,
                "rangeHigh": r_high,
                "rangePct": round((r_high / r_low - 1) * 100, 2) if r_low else 0,
            },
            "summary": (f"Delivery averaged {round(sum(pcts) / len(pcts), 1)}% over the last "
                        f"{len(pcts)} sessions; the latest session printed {last['delivPct']:.1f}% "
                        f"({_band(last['delivPct']).lower()}) with a {regime.lower()} reading."),
            "patterns": {
                "accumulationBase": {"detected": regime == "ACCUMULATION", "attempts": []},
                "stealthAccumulation": {"detected": avg3 >= median + 4 and abs(
                    (rows[-1]["close"] / rows[-3]["close"] - 1) * 100) < 2.0},
            },
            "hasBaseline": True,
            "baselineMedian": round(median, 1),
            "regime": regime,
            "score": round(last["delivPct"], 1),
        },
        "basis": "bhavcopy delivery quantity / traded quantity",
    }


def _band(pct: float) -> str:
    return "High" if pct >= 60 else "Normal" if pct >= 35 else "Low"


def _iso(ymd: str) -> str:
    return f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}" if len(ymd) == 8 else ymd


def _label(ymd: str) -> str:
    try:
        import datetime as _dt
        return _dt.date(int(ymd[:4]), int(ymd[4:6]), int(ymd[6:8])).strftime("%d %b")
    except Exception:
        return ymd
