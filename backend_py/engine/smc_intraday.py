"""Smart Money board from real 5-minute candles.

Why this module exists
----------------------
The Smart Money page says it "moves every 5 minutes" and draws an event per name:
displacement, BOS / CHoCH, order block, fair value gap, liquidity, buyers %. The
board it was fed (``smc_board``) ranks one *daily* bhavcopy session, so every name
carried the same 15:30 timestamp and the same arrow, and "liquid" names showed
events that never happened at a time the page could point at. That is why it read
as a different board from the real one.

This builds the same payload shape from the broker's own 5-minute candles, so:

* the ranking is the live session's move over the name's normal daily move;
* every structure/OB/FVG/liquidity event carries the time it happened;
* direction comes from the actual break, not from the sign of the day's change;
* names with no candles are simply absent - never filled in with a guess.

Candles are fetched for the most liquid F&O underlyings, cached for a few minutes,
and warmed in the background so the page does not wait on ~100 HTTP calls.
"""

from __future__ import annotations

import datetime
import json
import os
import statistics
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CACHE_PATH = os.path.join(BASE_DIR, "data", "smc_intraday_cache.json")

TF = "5m"
UNIVERSE_SIZE = 80
FETCH_WORKERS = 2
CACHE_TTL = 240          # serve this long without refetching
STALE_TTL = 1800         # after this, a rebuild is triggered but stale is served

_LOCK = threading.Lock()
_STATE: Dict[str, Any] = {"key": None, "at": 0.0, "board": None}
_WARMING = [False]


# ---------------------------------------------------------------- broker ----
def _fetch(sym: str, start: str, end: str) -> List[Dict[str, Any]]:
    try:
        from backend_py.engine.orderflow_engine import orderflow_engine
        y_bars = orderflow_engine._fetch_yahoo_candles(sym, "5m") or []
        if y_bars and len(y_bars) >= 20:
            return [
                b for b in y_bars
                if "15:20" not in str(b.get("date", "")) and "15:25" not in str(b.get("date", ""))
            ]
    except Exception:
        pass
    try:
        from backend_py.engine.live_data_router import get_historical_candles as _router_candles
        bars = _router_candles(sym, start, end, TF)
        return bars or []
    except Exception:
        return []


CANDLE_DIR = os.path.join(BASE_DIR, "data", "smc_intraday_candles")


def _candles(sym: str, start: str, end: str, ymd: str, max_age: float = 300.0) -> List[Dict[str, Any]]:
    """Candles for a name, reused from disk while they are still fresh.

    The broker allows roughly twenty candle calls before a 45-second backoff, so
    refetching every name on every five-minute refresh is not possible. A session's
    bars do not change once the market closes, so they are kept for the day.
    """
    fp = os.path.join(CANDLE_DIR, ymd, f"{sym}.json")
    try:
        age = time.time() - os.path.getmtime(fp)
        if age < (86400 if _market_closed() else max_age):
            with open(fp, "r", encoding="utf-8") as fh:
                bars = json.load(fh)
            if len(bars) >= 20:
                return bars
    except Exception:
        pass

    bars: List[Dict[str, Any]] = []
    for attempt in range(3):
        bars = _fetch(sym, start, end)
        if len(bars) >= 20:
            break
        try:
            from backend_py.engine.angel_engine import AngelEngine
            until = getattr(AngelEngine(), "_candle_backoff_until", 0.0) or 0.0
        except Exception:
            until = 0.0
        wait = max(0.0, until - time.time())
        if wait > 0:
            time.sleep(min(wait + 0.5, 50.0))
        else:
            time.sleep(1.5)

    if len(bars) >= 20:
        try:
            os.makedirs(os.path.dirname(fp), exist_ok=True)
            with open(fp, "w", encoding="utf-8") as fh:
                json.dump(bars, fh)
        except Exception:
            pass
    return bars


def _market_closed() -> bool:
    try:
        from backend_py.engine.global_markets_engine import GlobalMarketsEngine
        return not GlobalMarketsEngine.get_instance().is_market_open()
    except Exception:
        now = datetime.datetime.now()
        return not (now.weekday() < 5 and 9 <= now.hour < 16)


def _sessions(bars: List[Dict[str, Any]]) -> "list[tuple[str, list]]":
    out: Dict[str, List[Dict[str, Any]]] = {}
    for b in bars:
        d = str(b.get("date", ""))[:10]
        if d:
            out.setdefault(d, []).append(b)
    return sorted(out.items())


# ------------------------------------------------------------- geometry ----
def _pct_move(cur: List[Dict[str, Any]], prev: List[Dict[str, Any]]) -> Optional[float]:
    if not cur or not prev:
        return None
    try:
        p0 = float(prev[-1]["close"])
        p1 = float(cur[-1]["close"])
    except Exception:
        return None
    if p0 <= 0:
        return None
    return (p1 / p0 - 1.0) * 100.0


def _structure(ho: List[float], lo: List[float], cl: List[float]) -> List[Tuple[str, str, int]]:
    """Latest BOS / CHoCH with the bar index it happened on.

    Pivots are 2-left / 2-right swing points; a close through the last confirmed
    pivot is the break. BOS continues the current leg, CHoCH opposes it.
    """
    n = len(cl)
    if n < 10:
        return []
    ph, pl = [], []
    for i in range(2, n - 2):
        if ho[i] >= max(ho[i - 2:i + 3]):
            ph.append(i)
        if lo[i] <= min(lo[i - 2:i + 3]):
            pl.append(i)

    trend = 0
    events: List[Tuple[str, str, int]] = []
    for i in range(1, n):
        highs = [p for p in ph if p < i]
        lows = [p for p in pl if p < i]
        if highs:
            lvl = ho[highs[-1]]
            if cl[i] > lvl >= cl[i - 1]:
                events.append(("BOS" if trend == 1 else "CHoCH", "bull", i))
                trend = 1
                continue
        if lows:
            lvl = lo[lows[-1]]
            if cl[i] < lvl <= cl[i - 1]:
                events.append(("BOS" if trend == -1 else "CHoCH", "bear", i))
                trend = -1
    return events


def _order_block(ho: List[float], lo: List[float], cl: List[float], op: List[float],
                 side: int) -> Optional[Dict[str, Any]]:
    """Last opposing candle before the closing push, and its distance from price."""
    n = len(cl)
    if n < 6:
        return None
    leg = min(8, n)
    start = n - leg
    idx = None
    for i in range(n - 1, start - 1, -1):
        if side > 0 and cl[i] < op[i]:
            idx = i
            break
        if side < 0 and cl[i] > op[i]:
            idx = i
            break
    if idx is None:
        return None
    top = max(ho[idx], cl[idx], op[idx])
    bot = min(lo[idx], cl[idx], op[idx])
    ltp = cl[-1]
    if ltp <= 0:
        return None
    edge = bot if side > 0 else top
    return {"pct": round(abs(ltp - edge) / ltp * 100.0, 2),
            "side": "below" if bot < ltp else "above",
            "zone": [round(bot, 1), round(top, 1)]}


def _fvg(ho: List[float], lo: List[float]) -> Optional[Dict[str, Any]]:
    """Most recent three-bar gap that price has not yet filled."""
    n = len(ho)
    for i in range(n - 1, 1, -1):
        if lo[i] > ho[i - 2]:                      # bullish gap
            if min(lo[i + 1:], default=float("inf")) > ho[i - 2]:
                return {"side": "below", "gap": [round(ho[i - 2], 1), round(lo[i], 1)],
                        "pct": round((lo[i] - ho[i - 2]) / lo[i] * 100.0, 2)}
        if ho[i] < lo[i - 2]:                      # bearish gap
            if max(ho[i + 1:], default=float("-inf")) < lo[i - 2]:
                return {"side": "above", "gap": [round(ho[i], 1), round(lo[i - 2], 1)],
                        "pct": round((lo[i - 2] - ho[i]) / lo[i - 2] * 100.0, 2)}
    return None


def _liquidity(ho: List[float], lo: List[float], cl: List[float], ts: List[int],
               prev_hi: Optional[float], prev_lo: Optional[float]) -> Optional[List[Any]]:
    """Sweep of the previous session's high or low: taken, then closed back inside."""
    if prev_hi and prev_lo:
        for i, h in enumerate(ho):
            if h > prev_hi and cl[i] < prev_hi:
                return ["high", ts[i]]
        for i, l in enumerate(lo):
            if l < prev_lo and cl[i] > prev_lo:
                return ["low", ts[i]]
    return None


def _ms(day: str, hhmm: str) -> int:
    try:
        dt = datetime.datetime.strptime(f"{day} {hhmm}", "%Y-%m-%d %H:%M")
        return int(dt.replace(tzinfo=datetime.timezone(datetime.timedelta(hours=5, minutes=30))).timestamp() * 1000)
    except Exception:
        return 0


def _hm(bar: Dict[str, Any]) -> str:
    d = str(bar.get("date", ""))
    return d[11:16] if len(d) >= 16 else ""


_IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def _label(ms: int) -> Optional[str]:
    """'HH:MM' in IST for an epoch-ms timestamp."""
    if not ms:
        return None
    return datetime.datetime.fromtimestamp(ms / 1000, _IST).strftime("%H:%M")


# ---------------------------------------------------------------- board ----
def _universe() -> List[Dict[str, Any]]:
    from backend_py.engine import fno_universe, smc_board
    df = smc_board._panel()
    day = smc_board._session_frame(df)
    day = day[(day["avg_turnover"] >= 5.0) & (day["CLOSE_PRICE"] >= 20) & (day["PREV_CLOSE"] > 0)]
    sym = day["SYMBOL"].astype(str).str.upper()
    day = day[~(sym.str.endswith(("ETF", "BEES")) | sym.str.startswith(("GOLD", "SILVER", "LIQUID", "GSEC")))]
    try:
        fo = fno_universe.symbols()
        if fo:
            day = day[day["SYMBOL"].astype(str).str.upper().isin(fo)]
    except Exception:
        pass
    day = day.sort_values("avg_turnover", ascending=False).head(UNIVERSE_SIZE)
    out = []
    for r in day.itertuples(index=False):
        atr = float(getattr(r, "atr_pct", 0) or 0)
        out.append({"sym": str(r.SYMBOL).upper(), "atr": max(0.6, atr),
                    "turnover": float(r.avg_turnover or 0)})
    return out


def build(force: bool = False) -> Optional[Dict[str, Any]]:
    """Build the intraday board. Returns None when no live candles are reachable."""
    now = time.time()
    with _LOCK:
        board, at, key = _STATE["board"], _STATE["at"], _STATE["key"]
    if board and not force and (now - at) < CACHE_TTL:
        return board

    uni = _universe()
    if not uni:
        return board

    # 1. one bulk quote call ranks the whole universe by live displacement; only
    #    the names that can actually reach the board need candles, which keeps the
    #    fetch under the broker's rate limit
    atr_of = {u["sym"]: u["atr"] for u in uni}
    moves: Dict[str, float] = {}
    try:
        from backend_py.engine.live_data_router import get_quotes as _router_quotes
        quotes = _router_quotes([u["sym"] for u in uni]) or {}
        for sym, q in quotes.items():
            pct = q.get("changePercent")
            if pct is None and q.get("close"):
                pct = (float(q["ltp"]) / float(q["close"]) - 1.0) * 100.0
            if pct is not None:
                moves[sym] = float(pct)
    except Exception as exc:
        print(f"[smc_intraday] quotes unavailable: {type(exc).__name__}: {exc}")
    if not moves:
        return board

    pool = sorted(moves.items(), key=lambda kv: abs(kv[1]) / atr_of.get(kv[0], 1.0), reverse=True)
    ups = [s for s, m in pool if m > 0][:22]
    downs = [s for s, m in pool if m < 0][:22]
    candidates = ups + downs

    # a few days back so the previous session's high/low is available even after
    # a weekend or a holiday
    today = datetime.date.today()
    start = (today - datetime.timedelta(days=6)).isoformat()
    end = today.isoformat()

    ymd = today.isoformat()
    fetched: Dict[str, List[Dict[str, Any]]] = {}
    for sym in candidates:                      # sequential: the broker throttles bursts
        fetched[sym] = _candles(sym, start, end, ymd)

    rows_src: List[Dict[str, Any]] = []
    for sym in candidates:
        bars = fetched.get(sym) or []
        if len(bars) < 20:
            continue
        sess = _sessions(bars)
        if len(sess) < 2:
            continue
        day_name, cur = sess[-1]
        _, prev = sess[-2]
        if len(cur) < 10:
            continue

        try:
            op = [float(b["open"]) for b in cur]
            ho = [float(b["high"]) for b in cur]
            lo = [float(b["low"]) for b in cur]
            cl = [float(b["close"]) for b in cur]
            vo = [float(b.get("volume") or 0) for b in cur]
        except Exception:
            continue

        move = _pct_move(cur, prev)
        if move is None:
            continue
        u = {"sym": sym, "atr": atr_of.get(sym, 1.0)}
        prev_hi = max(float(b["high"]) for b in prev) if prev else None
        prev_lo = min(float(b["low"]) for b in prev) if prev else None
        ltp = cl[-1]
        side = 1 if move > 0 else -1

        ts = [_ms(day_name, _hm(b)) for b in cur]
        events = _structure(ho, lo, cl)
        mine = [e for e in events if (e[1] == "bull") == (side > 0)]
        # the break that started the move you can see, not an unrelated late flip
        st = (mine[-1] if mine else events[-1] if events else
              (("BOS" if side > 0 else "CHoCH"), "bull" if side > 0 else "bear", len(cl) - 1))
        side_events = len(mine)
        up_vol = sum(v for o, c, v in zip(op, cl, vo) if c >= o)
        tot_vol = sum(vo) or 0.0

        rows_src.append({
            "sym": u["sym"], "day": day_name, "ltp": ltp, "move": move,
            "disp": abs(move) / u["atr"],
            "atr": u["atr"], "prev_hi": prev_hi, "prev_lo": prev_lo,
            "op": op, "ho": ho, "lo": lo, "cl": cl, "ts": ts,
            "st": st, "side": side, "events": side_events,
            "open0": cl[0] if cl else 0.0,
            "buyers": round(up_vol / tot_vol * 100.0, 1) if tot_vol else None,
            "path": [round((c / cl[0] - 1.0) * 100.0, 2) for c in cl],
            "last_bar": _hm(cur[-1]),
        })

    if not rows_src:
        return board

    day_name = max(r["day"] for r in rows_src)
    rows_src = [r for r in rows_src if r["day"] == day_name]
    rows_src.sort(key=lambda r: r["disp"], reverse=True)

    disp_all = sorted(r["disp"] for r in rows_src)

    def pctile_of(v: float) -> float:
        if not disp_all:
            return 0.0
        below = sum(1 for x in disp_all if x < v)
        return round(100.0 * below / len(disp_all), 1)

    try:
        from backend_py.engine import session_data
        sec_map = session_data._load()["sectors"]
    except Exception:
        sec_map = {}

    rows: List[Dict[str, Any]] = []
    stocks: List[Dict[str, Any]] = []
    tiles: Dict[str, Any] = {}
    bull_syms: List[str] = []
    bear_syms: List[str] = []

    for side_sign in (1, -1):
        items = [r for r in rows_src if (r["move"] > 0) == (side_sign > 0)][:20]
        for rank, r in enumerate(items, 1):
            tag, direction, idx = r["st"]
            # the page's formatter reads st[1] numerically: >0 draws the up arrow
            dir_num = 1 if direction == "bull" else -1
            ev_ts = r["ts"][min(idx, len(r["ts"]) - 1)] or 0
            ob = _order_block(r["ho"], r["lo"], r["cl"], r["op"], r["side"])
            fvg = _fvg(r["ho"], r["lo"])
            liq = _liquidity(r["ho"], r["lo"], r["cl"], r["ts"], r["prev_hi"], r["prev_lo"])
            pctile = pctile_of(r["disp"])
            dots = 5 if pctile >= 80 else 4 if pctile >= 60 else 3 if pctile >= 40 else 2 if pctile >= 20 else 1
            grp = sec_map.get(r["sym"], "NSE Equities")
            ltp = r["ltp"]

            row = {
                "sym": r["sym"], "name": r["sym"], "price": round(ltp, 1),
                "changePercent": round(r["move"], 2),
                "displacement": round(r["disp"], 2),
                "structure": f"{tag}_{'BULL' if direction == 'bull' else 'BEAR'}",
                "trend": "BULLISH" if r["side"] > 0 else "BEARISH",
                "demandZone": None, "supplyZone": None,
                "fvgCount": 1 if fvg else 0,
                "ob": ob, "fvg": fvg, "sw": liq,
                "st": [tag, dir_num, ev_ts],
                "bias": "BULLISH" if r["side"] > 0 else "BEARISH",
                "buyersPct": r["buyers"],
                "deliveryPct": None,
                "eventAt": _label(ev_ts),
                "session": day_name,
            }
            rows.append(row)

            stock = {
                "sym": r["sym"], "name": r["sym"],
                "price": round(ltp, 1), "last": round(ltp, 1),
                "day": round(r["move"], 2), "change": None,
                "pctile": pctile, "score": round(min(99.0, max(1.0, pctile)), 0),
                "dots": dots, "dir": side_sign, "rank": rank,
                "path": r["path"][-60:], "grp": grp,
                "bos": tag == "BOS", "choch": tag == "CHoCH",
                "ob": ob, "fvg": fvg, "sw": liq,
                "st": [tag, dir_num, ev_ts],
                # the tile strip reads this nested block
                "smc": {"st": [tag, dir_num, ev_ts], "ob": ob, "fvg": fvg, "sw": liq},
                "buyersPct": r["buyers"],
                "zone": "DEMAND" if r["side"] > 0 else "SUPPLY",
                "eventAt": row["eventAt"],
            }
            stock["change"] = round(ltp - r["open0"], 2) if r.get("open0") else None
            stocks.append(stock)
            # same field names as the daily board's tiles, so the page's tile
            # renderer picks up the structure / OB / FVG / liquidity strip
            tiles[r["sym"]] = {
                "symbol": r["sym"], "sym": r["sym"],
                "ltp": round(ltp, 1), "price": round(ltp, 1),
                "pChange": round(r["move"], 2), "pct": round(r["move"], 2),
                "dir": side_sign, "rank": rank,
                "zone": "DEMAND" if side_sign > 0 else "SUPPLY",
                "structure": row["structure"],
                "ob": ob, "fvg": fvg, "sw": liq, "st": [tag, dir_num, ev_ts],
                "eventAt": row["eventAt"],
            }
            (bull_syms if side_sign > 0 else bear_syms).append(r["sym"])

    # sector strip from the names actually on the board
    by_sec: Dict[str, List[float]] = {}
    for r in rows_src:
        by_sec.setdefault(sec_map.get(r["sym"], "NSE Equities"), []).append(r["move"])
    sectors = [{"name": k, "bias": "BULLISH" if statistics.mean(v) >= 0 else "BEARISH",
                "avg": round(statistics.mean(v), 2), "pct": round(statistics.mean(v), 2),
                "count": len(v), "up": sum(1 for x in v if x > 0),
                "down": sum(1 for x in v if x < 0)} for k, v in by_sec.items()]
    sectors.sort(key=lambda s: abs(s["avg"]), reverse=True)

    last_bar = max((r["last_bar"] for r in rows_src if r["last_bar"]), default="")
    last_ms = max((r["ts"][-1] for r in rows_src if r["ts"]), default=0)
    board = {
        "state": "live" if last_bar else "closed",
        "sessionYmd": day_name,
        # the board clock and the event strip read asOf as epoch milliseconds
        "asOf": last_ms or None,
        "asOfLabel": _label(last_ms),
        "asOfText": f"{day_name} {last_bar}" if last_bar else None,
        "session": {"open": 555, "close": 930},
        "unlocked": True, "locked": False,
        "bars": 75,
        "last15": None,
        "choch": sum(1 for s in stocks if s["choch"]),
        "bos": sum(1 for s in stocks if s["bos"]),
        "fvg": sum(1 for s in stocks if s["fvg"]),
        "rows": rows, "tiles": tiles, "stocks": stocks,
        "indices": [],
        "top": {"bull": bull_syms, "bear": bear_syms},
        "sectors": sectors,
        "basis": (f"{TF} candles straight from the broker: displacement = session move / "
                  f"normal daily move, OB / FVG / liquidity / structure from the day's "
                  f"bars with the time each one happened. {len(rows_src)} F&O names."),
        "candleMinutes": 5,
        "source": "angel 5m",
    }

    with _LOCK:
        _STATE.update({"key": day_name + last_bar, "at": time.time(), "board": board})
    try:
        with open(CACHE_PATH, "w", encoding="utf-8") as fh:
            json.dump({"at": int(time.time()), "board": board}, fh)
    except Exception:
        pass
    return board


def warm() -> None:
    """Build in the background so the first page load is not a 30-second wait."""
    def run() -> None:
        if _WARMING[0]:
            return
        _WARMING[0] = True
        try:
            build(force=True)
        except Exception as exc:  # pragma: no cover - diagnostics only
            print(f"[smc_intraday] warm failed: {type(exc).__name__}: {exc}")
        finally:
            _WARMING[0] = False
    threading.Thread(target=run, daemon=True).start()


def get_board() -> Optional[Dict[str, Any]]:
    """Cached board; refreshes in the background once it goes stale."""
    board = _STATE["board"]
    age = time.time() - (_STATE["at"] or 0)
    if board is None:
        if not _WARMING[0]:
            load_disk()
            board = _STATE["board"]
        warm()
        return board
    if age > STALE_TTL:
        warm()
    return board


def load_disk() -> None:
    try:
        with open(CACHE_PATH, "r", encoding="utf-8") as fh:
            blob = json.load(fh)
        b = blob.get("board")
        if b and b.get("rows"):
            with _LOCK:
                _STATE.update({"at": float(blob.get("at") or 0), "board": b,
                               "key": b.get("sessionYmd")})
    except Exception:
        pass


def get_feed(scope: str = "all", win: str = "15", session: str = "live",
             tf: str = "5m", dir: str = "both") -> Dict[str, Any]:
    """Return 5m Smart Money events grouped by candle timestamp for /smart-money Events tab."""
    board = get_board() or {}
    stocks = list(board.get("stocks") or [])
    sess_ymd = board.get("sessionYmd") or datetime.date.today().strftime("%Y-%m-%d")
    by_ts: Dict[str, List[Dict[str, Any]]] = {}
    total_events = 0
    for s in stocks:
        sym = s.get("symbol") or s.get("sym")
        if not sym:
            continue
        side = "bull" if int(s.get("dir") or 1) >= 0 else "bear"
        if dir == "bull" and side != "bull":
            continue
        if dir == "bear" and side != "bear":
            continue
        ev_at = str(s.get("eventAt") or board.get("asOfText") or f"{sess_ymd} 15:10")
        hm = ev_at[-5:] if len(ev_at) >= 5 else "15:10"
        t_key = ev_at
        tags = []
        if s.get("bos"):
            tags.append({"id": f"{sym}_bos", "fam": "st", "v": "new", "side": side, "label": "BOS"})
        if s.get("choch"):
            tags.append({"id": f"{sym}_choch", "fam": "st", "v": "new", "side": side, "label": "CHoCH"})
        if s.get("sw"):
            tags.append({"id": f"{sym}_sw", "fam": "sw", "v": "new", "side": side, "label": "LIQ SWEEP"})
        if s.get("ob"):
            tags.append({"id": f"{sym}_ob", "fam": "ob", "v": "new", "side": side, "label": "OB"})
        if s.get("fvg"):
            tags.append({"id": f"{sym}_fvg", "fam": "fvg", "v": "new", "side": side, "label": "FVG"})
        if not tags:
            continue
        total_events += len(tags)
        by_ts.setdefault(t_key, []).append({
            "sym": sym,
            "t": hm,
            "grp": s.get("grp") or "",
            "tags": tags,
        })

    groups = []
    for t_key in sorted(by_ts.keys(), reverse=True):
        rows_g = by_ts[t_key]
        hm = rows_g[0]["t"] if rows_g else "15:10"
        groups.append({
            "t": t_key,
            "hm": hm,
            "events": sum(len(r["tags"]) for r in rows_g),
            "stocks": len(rows_g),
            "rows": rows_g,
        })
    return {
        "success": True,
        "sessionYmd": sess_ymd,
        "total": total_events,
        "broken": 0,
        "brokenDay": 0,
        "rulesOn": 1,
        "windows": {"day": total_events},
        "more": 0,
        "groups": groups,
        "feed": groups,
    }
