"""That session's smart-money events, counted per candle size.

The Smart Money page's "That session" strip counts breaks of structure, changes of character,
fair value gaps, gaps filled, order blocks formed / tested / broken and liquidity sweeps. Each
count keeps its events - stock, side, time and price - so a tile opens into the list of what
actually happened, and clicking a row opens that stock's chart.

The bars are the ones the live cycle already holds for every F&O stock (5-minute OHLC built
from the 1-minute tape). A 15-, 30- or 60-minute count is the same bars resampled, so every
number is a real event on the session's own prices, never a sample or an estimate.
"""
import threading
import time

import pandas as pd

from . import smc
from . import structure as S
from .market import IST

# The eight tiles, in the order the page shows them.
KINDS = ("bos", "choch", "fvg", "gap", "obTested", "obBroken", "sweep", "ob")

LABEL = {
    "bos": "breaks of structure",
    "choch": "changes of character",
    "fvg": "fair value gaps formed",
    "gap": "gaps filled",
    "obTested": "order blocks tested",
    "obBroken": "order blocks broken",
    "sweep": "liquidity sweeps",
    "ob": "order blocks formed",
}

SESSION_OPEN = (9, 15)
_MEMO = {}
_BUILDING = set()


def candle_size(tf):
    """Only the sizes the page offers; anything else falls back to 5 minutes."""
    try:
        n = int(tf)
    except Exception:
        return 5
    return 60 if n >= 60 else 30 if n >= 30 else 15 if n >= 15 else 5


def _frame(bars, tf):
    """5-minute OHLC rows -> an OHLC frame at `tf` minutes on today's IST session clock."""
    rows = [list(b[:4]) for b in (bars or []) if b is not None and len(b) >= 4]
    if len(rows) < 3:
        return None
    start = pd.Timestamp.now(tz=IST).normalize() + pd.Timedelta(hours=SESSION_OPEN[0], minutes=SESSION_OPEN[1])
    idx = pd.DatetimeIndex([start + pd.Timedelta(minutes=5 * i) for i in range(len(rows))])
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx, dtype="float64")
    df["volume"] = 0.0
    if tf and tf > 5:
        df = df.resample("%dmin" % int(tf), origin=start, label="left", closed="left").agg(
            {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna()
    return df if len(df) >= 4 else None


def events(bars, tf=5, pdh=None, pdl=None, pdc=None, open_px=None):
    """Every smart-money event of one stock's session, as (kind, side, time, price)."""
    df = _frame(bars, tf)
    if df is None:
        return []
    try:
        # Only the two steps the counts need. S.analyse also builds EMAs/ATR/regime over
        # the whole frame, which fails on a short early-session frame (ema50.iloc[-10])
        # and used to throw away every event count until 10 candles existed.
        ev, _ = S.structure_events(df, S.label_swings(S.swings(df, 2)))
    except Exception:
        return []
    out = []
    for _, e in ev.iterrows():
        kind = "choch" if str(e.get("type", "")).upper().startswith("C") else "bos"
        out.append({"kind": kind, "side": "bull" if e["dir"] == "bull" else "bear",
                    "t": e["time"], "px": float(e["level"])})
    try:
        for z in smc.fvgs(df):
            out.append({"kind": "fvg", "side": "bull" if z["dir"] > 0 else "bear",
                        "t": z["time"], "px": (z["lo"] + z["hi"]) / 2.0})
    except Exception:
        pass
    try:
        for ob in smc.order_blocks(df, ev):
            side = "bull" if ob["dir"] > 0 else "bear"
            px = (ob["lo"] + ob["hi"]) / 2.0
            out.append({"kind": "ob", "side": side, "t": ob["formed"], "px": px})
            if ob.get("tested"):
                out.append({"kind": "obTested", "side": side, "t": ob["formed"], "px": px})
            if ob.get("broken"):
                out.append({"kind": "obBroken", "side": side, "t": ob["formed"], "px": px})
    except Exception:
        pass
    # Liquidity: a bar that wicks through a level and closes back inside it - through
    # yesterday's high / low when the feed carries them, else through the session's own
    # opening range (the first 15 minutes), which is the same idea on today's data.
    # A NaN counts as missing: NaN is truthy, so it used to skip the opening-range fallback
    # and then never match any bar, and the sweep tile stayed at 0 for every stock.
    def _num(v):
        try:
            f = float(v)
        except Exception:
            return None
        return f if f == f and f > 0 else None
    pdh, pdl, pdc = _num(pdh), _num(pdl), _num(pdc)
    levels = []
    if pdh:
        levels.append((pdh, "bear", 0))
    if pdl:
        levels.append((pdl, "bull", 0))
    if not pdh and len(df) > 4:
        levels.append((float(df["high"].iloc[:3].max()), "bear", 3))
    if not pdl and len(df) > 4:
        levels.append((float(df["low"].iloc[:3].min()), "bull", 3))
    for lvl, side, start in levels:
        after = df.iloc[start:]
        if side == "bear":
            hit = after[(after["high"] > lvl) & (after["close"] < lvl)]
        else:
            hit = after[(after["low"] < lvl) & (after["close"] > lvl)]
        if len(hit):
            out.append({"kind": "sweep", "side": side, "t": hit.index[0], "px": lvl})
    # A gap only counts once price has traded back through yesterday's close.
    try:
        op = _num(open_px)
        if pdc and op:
            gap = (op / pdc - 1) * 100
            if abs(gap) >= 0.2:
                filled = df[df["low"] <= pdc] if gap > 0 else df[df["high"] >= pdc]
                if len(filled):
                    out.append({"kind": "gap", "side": "bear" if gap > 0 else "bull",
                                "t": filled.index[0], "px": pdc})
    except Exception:
        pass
    return out


def _row(sym, s, e):
    t = pd.Timestamp(e["t"]).tz_convert(IST)
    return {
        "sym": sym,
        "side": e["side"],
        "t": t.strftime("%H:%M"),
        "m": int(t.hour * 60 + t.minute),
        "px": round(float(e["px"]), 2),
        "pct": s.get("pct"),
        "from_open": s.get("from_open"),
    }


# Structure and order blocks need a run of candles before they mean anything. A swing with
# look-ahead 2 needs 5 candles (one pivot), so 5 is the true minimum: the 15-minute view can
# count from about 10:30 instead of waiting for 10 candles at 11:45, and 30 / 60 minutes fill
# as the session grows. Fewer than 5 still shows "—" with the real candle count and the wait.
MIN_CANDLES = 5


def count(stocks, tf=5):
    """The eight tile counts and, for each, every event behind them, earliest first."""
    tf = candle_size(tf)
    tiles = {k: 0 for k in KINDS}
    rows = {k: [] for k in KINDS}
    short = 0
    max_candles = 0
    for sym, s in (stocks or {}).items():
        bars = s.get("bars")
        if not bars:
            continue
        avail = (len(bars) * 5) // tf
        if avail > max_candles:
            max_candles = avail
        if avail < MIN_CANDLES:
            short += 1
            continue
        for e in events(bars, tf, s.get("pdh"), s.get("pdl"), s.get("pdc"), s.get("open")):
            k = e["kind"]
            if k not in rows:
                continue
            tiles[k] += 1
            rows[k].append(_row(sym, s, e))
    for k in rows:
        rows[k].sort(key=lambda r: (r["m"], r["sym"]))
    with_bars = sum(1 for s in (stocks or {}).values() if s.get("bars"))
    return {"tf": tf, "tiles": tiles, "events": rows, "stocks": with_bars,
            "counted": with_bars - short, "short": short, "candles": max_candles,
            "min_candles": MIN_CANDLES}


def session(stocks, tf=5, ttl=10.0):
    """The last count for this candle size, refreshed in the background.

    Counting every F&O stock takes longer than the page's proxy will wait, so the request
    never does the work: it returns what is cached and starts a build when the cache is old.
    """
    tf = candle_size(tf)
    now = time.time()
    hit = _MEMO.get(tf)
    if hit and (now - hit[0]) < ttl:
        return hit[1]
    if tf not in _BUILDING:
        _BUILDING.add(tf)
        snap = dict(stocks or {})

        def work():
            try:
                _MEMO[tf] = (time.time(), count(snap, tf))
            except Exception:
                pass
            finally:
                _BUILDING.discard(tf)

        threading.Thread(target=work, daemon=True, name="sm-session-%d" % tf).start()
    if hit:
        return dict(hit[1], stale=True)
    return {"tf": tf, "tiles": {k: 0 for k in KINDS}, "events": {k: [] for k in KINDS},
            "stocks": 0, "building": True}
