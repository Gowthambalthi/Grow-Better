"""Real RSI(14), ADX(14) and RS rating for the live custom scanner.

The scanner used to derive these from the day's change:

    rsi = 50 + perf1M*0.9 + perf1W*0.6 + chg*0.5
    adx = 26 + |chg|*1.5          # never below 26
    rs_rating = 75 + chg*2        # 30 distinct values across the whole market

Here they are computed from the daily bhavcopy panels instead, with the same
definitions the backtester uses (`scanner_backtest._features`) so that a live
scan and its backtest mean the same thing:

* RSI(14) - Wilder smoothing of gains and losses over the close series;
* ADX(14) - Wilder directional movement, smoothed TR/+DM/-DM, DX, then Wilder
  average of DX (the backtester has no ADX, so this is the standard definition);
* RS rating - percentile (1-99) of the 3-month return across the whole universe
  on the latest session, exactly like `rs_rank` in the backtest features.

A symbol without enough bars gets `None`. Nothing is filled in.
"""

import os
import threading
from typing import Any, Dict, Optional

import numpy as np
import pandas as pd

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PANEL_FILES = (
    "data/bhav_panel_250d.parquet",
    "data/scanner_backtest_panel.parquet",
)
LOOKBACK = 260          # bars kept per symbol
MIN_BARS_RSI = 15       # 14 changes
MIN_BARS_ADX = 30       # 14 for DI + 14 for the ADX average
MIN_BARS_RS = 64        # 63 sessions for the 3-month return

_cache: Optional[Dict[str, Dict[str, Any]]] = None
_lock = threading.Lock()


def _load_panel() -> pd.DataFrame:
    frames = []
    for rel in PANEL_FILES:
        path = os.path.join(BASE_DIR, rel)
        if not os.path.exists(path):
            continue
        try:
            frames.append(pd.read_parquet(
                path, columns=["SYMBOL", "DATE_INT", "HIGH_PRICE", "LOW_PRICE", "CLOSE_PRICE"]))
        except Exception as exc:
            print(f"[scanner_indicators] {rel} unreadable: {exc}", flush=True)
    if not frames:
        return pd.DataFrame(columns=["SYMBOL", "DATE_INT", "HIGH_PRICE", "LOW_PRICE", "CLOSE_PRICE"])
    df = pd.concat(frames, ignore_index=True)
    df["DATE_INT"] = pd.to_numeric(df["DATE_INT"], errors="coerce")
    df = df.dropna(subset=["DATE_INT", "CLOSE_PRICE"])
    df = df.drop_duplicates(subset=["SYMBOL", "DATE_INT"], keep="last")
    return df.sort_values(["SYMBOL", "DATE_INT"])


def _rsi_wilder(close: pd.Series, period: int = 14) -> Optional[float]:
    if len(close) < period + 1:
        return None
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    g, l = gain.iloc[-1], loss.iloc[-1]
    if pd.isna(g) or pd.isna(l):
        return None
    if l == 0:
        return 100.0 if g > 0 else 50.0
    rs = g / l
    return float(100.0 - (100.0 / (1.0 + rs)))


def _adx_wilder(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> Optional[float]:
    """Wilder's ADX. Requires 2 * period bars for a mean of the first DX values."""
    if len(close) < 2 * period:
        return None
    h = high.to_numpy(dtype=float)
    l = low.to_numpy(dtype=float)
    c = close.to_numpy(dtype=float)
    prev_c = np.roll(c, 1)
    prev_h = np.roll(h, 1)
    prev_l = np.roll(l, 1)

    tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
    up = h - prev_h
    down = prev_l - l
    plus_dm = np.where((up > down) & (up > 0), up, 0.0)
    minus_dm = np.where((down > up) & (down > 0), down, 0.0)

    tr_s = np.zeros_like(tr)
    p_s = np.zeros_like(tr)
    m_s = np.zeros_like(tr)
    tr_s[period] = tr[1:period + 1].sum()
    p_s[period] = plus_dm[1:period + 1].sum()
    m_s[period] = minus_dm[1:period + 1].sum()
    for i in range(period + 1, len(tr)):
        tr_s[i] = tr_s[i - 1] - tr_s[i - 1] / period + tr[i]
        p_s[i] = p_s[i - 1] - p_s[i - 1] / period + plus_dm[i]
        m_s[i] = m_s[i - 1] - m_s[i - 1] / period + minus_dm[i]

    with np.errstate(divide="ignore", invalid="ignore"):
        di_plus = 100.0 * p_s / tr_s
        di_minus = 100.0 * m_s / tr_s
        dx = 100.0 * np.abs(di_plus - di_minus) / (di_plus + di_minus)

    dx = dx[period:]
    dx = dx[np.isfinite(dx)]
    if len(dx) < period:
        return None
    adx = float(np.mean(dx[:period]))
    for v in dx[period:]:
        adx = (adx * (period - 1) + v) / period
    return float(adx)


def _compute() -> Dict[str, Dict[str, Any]]:
    df = _load_panel()
    if df.empty:
        return {}
    tail = df.groupby("SYMBOL", sort=False).tail(LOOKBACK)
    out: Dict[str, Dict[str, Any]] = {}
    ret3m: Dict[str, float] = {}

    for sym, g in tail.groupby("SYMBOL", sort=False):
        close = g["CLOSE_PRICE"].astype(float).reset_index(drop=True)
        n = len(close)
        rec = {
            "rsi": _rsi_wilder(close) if n >= MIN_BARS_RSI else None,
            "rsi2": _rsi_wilder(close, 2) if n >= 5 else None,
            "adx": _adx_wilder(g["HIGH_PRICE"].astype(float).reset_index(drop=True),
                               g["LOW_PRICE"].astype(float).reset_index(drop=True), close)
            if n >= MIN_BARS_ADX else None,
            "rs_raw": None,
            "bars": int(n),
            "asof": int(g["DATE_INT"].iloc[-1]),
        }
        if n >= MIN_BARS_RS and close.iloc[-64] > 0:
            rec["rs_raw"] = float((close.iloc[-1] / close.iloc[-64] - 1.0) * 100.0)
            ret3m[str(sym)] = rec["rs_raw"]
        out[str(sym)] = rec

    if ret3m:
        s = pd.Series(ret3m, dtype=float)
        pct = s.rank(pct=True) * 100.0
        for sym, p in pct.items():
            out[sym]["rs_rating"] = int(max(1, min(99, round(float(p)))))
    for rec in out.values():
        rec.pop("rs_raw", None)
        rec.setdefault("rs_rating", None)
    return out


def get_metrics() -> Dict[str, Dict[str, Any]]:
    """Cached {SYMBOL: {rsi, adx, rs_rating, bars, asof}} for the whole universe."""
    global _cache
    if _cache is not None:
        return _cache
    with _lock:
        if _cache is None:
            try:
                _cache = _compute()
                got = sum(1 for v in _cache.values() if v.get("rsi") is not None)
                got_a = sum(1 for v in _cache.values() if v.get("adx") is not None)
                got_r = sum(1 for v in _cache.values() if v.get("rs_rating") is not None)
                print(f"[scanner_indicators] {len(_cache)} symbols: rsi {got}, adx {got_a}, "
                      f"rs {got_r}", flush=True)
            except Exception as exc:
                print(f"[scanner_indicators] failed: {exc}", flush=True)
                _cache = {}
    return _cache


def refresh() -> None:
    global _cache
    with _lock:
        _cache = None
    get_metrics()
