"""Money Flow - traded-value flow for NSE equities, computed from real data.

Two sources, no invented numbers:

  * the stored NSE bhavcopy panel - last completed session's traded value,
    traded quantity, delivery share and the 20-session volume pace;
  * live Angel One quotes while the market is open - last price, day change and
    cumulative traded quantity, which gives today's running traded value and
    today's pace against the same 20-session average.

What the feed cannot tell us is kept empty rather than guessed:

  * delivery share is only published after the close, so an open session has
    ``b = None`` (and net buy/sell, which is delivery-weighted, likewise)
  * there are no individual trade prints, so ``whales`` is empty
  * no per-stock intraday buckets exist, so the 15m / 1h windows are not
    emitted at all and the page falls back to "today" (it shows the window as
    unavailable instead of a modelled number)
  * the 5-minute market heartbeat only contains buckets this process actually
    sampled while the market was open
"""

import datetime
import json
import os
import threading
import time
from typing import Any, Dict, List, Optional

from backend_py.engine import coins_wallet, session_data

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BEAT_PATH = os.path.join(BASE_DIR, "data", "money_flow_beat.json")

OPEN_MINUTE = 555   # 09:15 IST
CLOSE_MINUTE = 930  # 15:30 IST
BUCKET = 5
BUCKETS = (CLOSE_MINUTE - OPEN_MINUTE) // BUCKET  # 75

_IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))

_BEAT: Dict[str, Any] = {"ymd": None, "totals": {}, "saved": 0.0}
_BEAT_LOCK = threading.Lock()

# 5-minute figures from our own quote sampling. Angel's candle endpoint is too
# rate-limited to read 5-minute bars for hundreds of names, so the tape is built
# from quotes this process already holds: a sample every ~30 s of
# (time, cumulative volume, last price). From it the page gets the value traded
# in the last five minutes, that value against the stock's normal five-minute
# value, and the share of volume that printed while the price was rising - the
# buyer-led share behind the net figures.
# Two tapes. `_TAPE` takes a sample of every quoted name (volume and price), which
# is what the 15-minute and hour windows and the pace need. `_TAPE_F` holds only
# the samples taken with a deliberate quote call: a cached quote repeats its
# price, so only a fresh pair of samples can say which side was in a hurry.
_TAPE: Dict[str, List[Any]] = {}
_TAPE_F: Dict[str, List[Any]] = {}
_TAPE_LOCK = threading.Lock()
_TAPE_KEEP = 6 * 3600.0
_TAPE_STARTED = False
_TAPE_SEEDED = [False]
_TAPE_PATH = os.path.join("data", "money_flow_tape.json")
_TAPE_SAVED = [0.0]
_TAPE_SEED_AT = [0.0]
# the names on screen right now: sampled with a fresh quote call every 30 s
_TAPE_WATCH: List[str] = []


def _tape_append(quotes: Dict[str, Dict[str, Any]], fresh: bool = False) -> None:
    target = _TAPE_F if fresh else _TAPE
    now = time.time()
    with _TAPE_LOCK:
        for sym, q in (quotes or {}).items():
            try:
                vol = float(q.get("volume") or q.get("volume_traded") or 0.0)
                ltp = float(q.get("ltp") or q.get("last_price") or 0.0)
            except (TypeError, ValueError):
                continue
            if vol <= 0 or ltp <= 0:
                continue
            arr = target.setdefault(sym, [])
            if arr and now - arr[-1][0] < (5.0 if fresh else 20.0):
                continue
            arr.append((now, vol, ltp))
            while arr and now - arr[0][0] > _TAPE_KEEP:
                arr.pop(0)
            if len(arr) > 600:
                del arr[:200]


def _tape_load() -> None:
    """Windows outlive a restart: today's samples are read back from disk."""
    try:
        import json as _json
        with open(_TAPE_PATH, "r", encoding="utf-8") as fh:
            blob = _json.load(fh)
    except Exception:
        return
    if blob.get("ymd") != time.strftime("%Y-%m-%d"):
        return
    cutoff = time.time() - _TAPE_KEEP
    restored = 0
    with _TAPE_LOCK:
        for key, target in (("tape", _TAPE), ("fresh", _TAPE_F)):
            for sym, rows in (blob.get(key) or {}).items():
                keep = [tuple(r) for r in rows if r and r[0] >= cutoff]
                if keep:
                    target[sym] = keep
                    restored += len(keep)
    if restored:
        print(f"[money-flow] tape restored: {restored} samples", flush=True)


def _tape_save() -> None:
    if time.time() - _TAPE_SAVED[0] < 60.0:
        return
    _TAPE_SAVED[0] = time.time()
    try:
        import json as _json
        cutoff = time.time() - _TAPE_KEEP
        with _TAPE_LOCK:
            blob = {"ymd": time.strftime("%Y-%m-%d"),
                    "tape": {k: [list(map(float, r)) for r in v if r[0] >= cutoff]
                             for k, v in _TAPE.items()},
                    "fresh": {k: [list(map(float, r)) for r in v if r[0] >= cutoff]
                              for k, v in _TAPE_F.items()}}
        tmp = _TAPE_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            _json.dump(blob, fh)
        os.replace(tmp, _TAPE_PATH)
    except Exception:
        pass


def _tape_loop() -> None:
    while True:
        try:
            if _market_open():
                syms = list(_TAPE_WATCH)[:40]
                if syms:
                    got = _live_quotes(syms)
                    if got:
                        _tape_append(got, fresh=True)
                _tape_save()
                # top the hour history up five names at a time: the candle
                # endpoint rate-limits a burst, but not a slow trickle
                if time.time() - _TAPE_SEED_AT[0] > 600.0:
                    _TAPE_SEED_AT[0] = time.time()
                    hour_ago = time.time() - 3600.0
                    todo = [x for x in _TAPE_WATCH
                            if not (_TAPE.get(x) and _TAPE[x][0][0] < hour_ago)]
                    if todo:
                        threading.Thread(target=_tape_seed, args=(todo[:5],),
                                         name="vl-mf-seed-more", daemon=True).start()
        except Exception:
            pass
        time.sleep(30.0)


def _tape_seed(symbols: List[str]) -> None:
    """Backfill today's tape for the names on screen from their 5-minute bars.

    Without this the 15-minute and hour tabs stay empty until the sampler has
    been running that long. The bars are the feed's own, so the seeded points
    are real trades, five minutes apart.
    """
    try:
        from backend_py.engine.angel_engine import angel_engine
        if not angel_engine or not angel_engine.is_connected():
            return
    except Exception:
        return
    today = time.strftime("%Y-%m-%d")
    # the candle endpoint rate-limits quickly, so seed only the handful the page
    # leads with; the live tape covers the rest as it fills
    for sym in list(dict.fromkeys(symbols))[:8]:
        bars = None
        for attempt in range(3):
            try:
                bars = angel_engine.get_historical_candles(sym, today, today + " 15:30", "5minute")
            except Exception:
                bars = None
            if bars:
                break
            time.sleep(20.0)
        if not bars:
            continue
        cum = 0.0
        rows: List[tuple] = []
        for b in bars:
            stamp = str(b.get("date") or "")
            if stamp[:10] != today:
                continue
            try:
                cum += float(b.get("volume") or 0.0)
                ts = datetime.datetime.fromisoformat(stamp).timestamp()
                close = float(b.get("close") or 0.0)
            except Exception:
                continue
            if close > 0:
                rows.append((ts, cum, close))
        if rows:
            with _TAPE_LOCK:
                for target in (_TAPE, _TAPE_F):
                    have = {int(r[0]) for r in target.get(sym, [])}
                    merged = list(target.get(sym, [])) + [r for r in rows if int(r[0]) not in have]
                    target[sym] = sorted(merged, key=lambda r: r[0])
        time.sleep(4.0)


def _tape_seed_once() -> None:
    """Seed the windows as soon as we know which names are on screen."""
    if _TAPE_SEEDED[0]:
        return
    syms = list(_TAPE_WATCH)[:8]
    if not syms:
        return
    _TAPE_SEEDED[0] = True
    threading.Thread(target=_tape_seed, args=(syms,), name="vl-mf-seed", daemon=True).start()


def _tape_start() -> None:
    global _TAPE_STARTED
    if _TAPE_STARTED:
        return
    _TAPE_STARTED = True
    _tape_load()
    threading.Thread(target=_tape_loop, name="vl-mf-tape", daemon=True).start()


def _session_minute() -> int:
    t = time.localtime()
    return max(0, t.tm_hour * 60 + t.tm_min - OPEN_MINUTE)


def _tape_now() -> float:
    """Where "now" sits for the windows.

    After the close the tape stops growing, so measuring a window against the
    wall clock made every window empty for the rest of the evening. The windows
    are about the session, so a closed session is read as of its own 15:30.
    """
    now = time.time()
    if _market_open():
        return now
    t = time.localtime()
    close_ts = datetime.datetime(t.tm_year, t.tm_mon, t.tm_mday,
                                 CLOSE_MINUTE // 60, CLOSE_MINUTE % 60).timestamp()
    return min(now, close_ts)


def _tape_stats(symbol: str, normal_daily_cr: float,
                session_cr: float = 0.0) -> Dict[str, Any]:
    """Last five minutes: value traded, that value against normal, buyer share."""
    arr = _TAPE.get(symbol) or []
    if len(arr) < 2:
        return {}
    now = _tape_now()
    recent = [a for a in arr if now - 330.0 <= a[0] <= now]
    out: Dict[str, Any] = {}
    if len(recent) >= 2:
        first, last = recent[0], recent[-1]
        span = last[0] - first[0]
        dv = last[1] - first[1]
        # only from an almost-full window; a short slice scaled up would print a
        # wrong "/ 5 min" number
        if dv >= 0 and span >= 270:
            v5 = round(dv * last[2] / 1e7, 2)
            # a five-minute slice holding most of a long session's turnover means
            # the first sample predates this quote carrying its volume
            implausible = (session_cr > 0 and _session_minute() > 60
                           and v5 > 0.4 * session_cr)
            if (session_cr <= 0 or v5 <= session_cr) and not implausible:
                out["v5"] = v5
            else:
                v5 = 0.0
            normal_5m = (normal_daily_cr / BUCKETS) * (span / 300.0) if normal_daily_cr > 0 else 0.0
            if normal_5m > 0 and out.get("v5") is not None:
                out["p5"] = round(v5 / normal_5m, 2)

    def share(rows: List[tuple]) -> Optional[float]:
        """Volume on a rising price counts for buyers, falling for sellers, an
        unchanged price splits evenly; needs six moved intervals to be a share."""
        up = down = flat = 0.0
        moves = 0
        for i in range(1, len(rows)):
            dvol = rows[i][1] - rows[i - 1][1]
            if dvol <= 0:
                continue
            dp = rows[i][2] - rows[i - 1][2]
            if dp > 0:
                up += dvol
                moves += 1
            elif dp < 0:
                down += dvol
                moves += 1
            else:
                flat += dvol
        total = up + down + flat
        if total > 0 and moves >= 6:
            return round((up + 0.5 * flat) / total * 100.0, 1)
        return None

    # prefer the deliberate quote calls; the cached pool repeats a price and
    # carries no direction, so it is only the fallback once the market is shut
    got = share(list(_TAPE_F.get(symbol) or []))
    if got is None:
        got = share([a for a in arr if a[0] <= now])
    if got is not None:
        out["b"] = got
    return out


def _tape_window(symbol: str, minutes: int, normal_daily_cr: float,
                 session_cr: float) -> Optional[List[Any]]:
    """The rolling window the 15-minute and hour tabs show: [v, p, b, n, c]."""
    arr = _TAPE.get(symbol) or []
    if len(arr) < 2:
        return None
    now = _tape_now()
    cutoff = now - minutes * 60.0
    span_rows = [a for a in arr if a[0] <= now]
    if len(span_rows) < 2:
        return None
    last = span_rows[-1]
    base = None
    for a in arr:
        if a[0] <= cutoff + 90.0:
            base = a
            if a[0] >= cutoff - 30.0:
                break
    if base is None or base[1] <= 0 or base[2] <= 0:
        return None
    if last[0] - base[0] < minutes * 60.0 * 0.6:
        return None
    dv = last[1] - base[1]
    if dv < 0:
        return None
    v = round(dv * last[2] / 1e7, 2)
    if session_cr > 0 and v > session_cr:
        return None
    if session_cr > 0 and _session_minute() > 90 and v > 0.6 * session_cr:
        return None
    pace = None
    if normal_daily_cr > 0:
        pace = round(v / max(1e-9, (normal_daily_cr / BUCKETS) * (minutes / 5.0)), 2)
    def window_share(rows: List[tuple]) -> Optional[float]:
        up = down = flat = 0.0
        moves = 0
        for i in range(1, len(rows)):
            if rows[i][0] < cutoff or rows[i][1] <= rows[i - 1][1]:
                continue
            dvol = rows[i][1] - rows[i - 1][1]
            dp = rows[i][2] - rows[i - 1][2]
            if dp > 0:
                up += dvol
                moves += 1
            elif dp < 0:
                down += dvol
                moves += 1
            else:
                flat += dvol
        tot = up + down + flat
        return round((up + 0.5 * flat) / tot * 100.0, 1) if tot > 0 and moves >= 3 else None

    buy = window_share(list(_TAPE_F.get(symbol) or []))
    if buy is None:
        buy = window_share(span_rows)
    net = round(v * (2.0 * buy / 100.0 - 1.0), 2) if buy is not None else None
    chg = round((last[2] / base[2] - 1.0) * 100.0, 2)
    return [v, pace, buy, net, chg]


def _beat_buy_tape() -> List[Optional[float]]:
    """Buyers' share per five-minute bucket, from the same tape."""
    up = [0.0] * BUCKETS
    dn = [0.0] * BUCKETS
    flat = [0.0] * BUCKETS
    for arr in list(_TAPE.values()):
        for i in range(1, len(arr)):
            dvol = arr[i][1] - arr[i - 1][1]
            if dvol <= 0:
                continue
            # the sample rows are (timestamp, cumulative volume, price); the old
            # guard here demanded a fourth field that never existed, so this
            # series stayed empty and the heartbeat drew volume but no share
            tm = time.localtime(arr[i][0])
            idx = (tm.tm_hour * 60 + tm.tm_min - OPEN_MINUTE) // BUCKET
            if idx < 0 or idx >= BUCKETS:
                continue
            dp = arr[i][2] - arr[i - 1][2]
            # weight by rupees, not shares: this sums across every name, so raw
            # share counts would let a low-priced stock outvote a large one
            val = dvol * arr[i][2]
            if dp > 0:
                up[idx] += val
            elif dp < 0:
                dn[idx] += val
            else:
                flat[idx] += val
    out: List[Optional[float]] = []
    for i in range(BUCKETS):
        tot = up[i] + dn[i] + flat[i]
        out.append(round((up[i] + 0.5 * flat[i]) / tot * 100.0, 1) if tot > 0 else None)
    return out

def _slug(name: str) -> str:
    return (name or "OTHER").replace("NIFTY ", "").replace("-", "_").replace(" ", "").strip().lower() or "other"


def _label(name: str) -> str:
    # "NIFTY 500" arrives as "500" once the index prefix is stripped
    n = (name or "").strip()
    if n in ("500", "NIFTY 500"):
        return "Nifty 500"
    keep = {"IT", "PSU", "FMCG", "MNC", "CPSE", "PSE", "ETF"}
    return " ".join(w if w in keep else w.capitalize() for w in n.split())


def _ist_now() -> datetime.datetime:
    return datetime.datetime.now(_IST)


def _market_open() -> bool:
    try:
        from backend_py.engine.global_markets_engine import GlobalMarketsEngine
        return bool(GlobalMarketsEngine.get_instance().is_market_open())
    except Exception:
        return False


def _live_quotes(symbols: List[str]) -> Dict[str, Dict[str, Any]]:
    """Live quote pool, refreshed for the symbols we actually show."""
    try:
        from backend_py.engine.market_engine import MarketEngine
        me = MarketEngine.get_instance()
        pool = dict(getattr(me, "angel_quotes", {}) or {})
        try:
            from backend_py.engine.angel_engine import angel_engine
        except Exception:
            angel_engine = None
        if angel_engine is not None and angel_engine.is_connected() and symbols:
            fresh = {}
            for i in range(0, min(len(symbols), 250), 50):
                got = angel_engine.get_quotes(symbols[i:i + 50], max_age_seconds=30.0)
                if got:
                    fresh.update(got)
            if fresh:
                me.update_from_angel_quotes(fresh)
                pool.update(fresh)
                pool.update(dict(getattr(me, "angel_quotes", {}) or {}))
        return pool
    except Exception:
        return {}


# --- 5-minute heartbeat ----------------------------------------------------
# Sampled from the live board's own market total, so a bar is a real difference
# between two observations a few minutes apart - never a modelled curve.

def _beat_load(ymd: str) -> Dict[int, float]:
    with _BEAT_LOCK:
        if _BEAT.get("ymd") == ymd:
            return _BEAT["totals"]
        totals: Dict[int, float] = {}
        try:
            with open(BEAT_PATH, encoding="utf-8") as fh:
                blob = json.load(fh)
            if blob.get("ymd") == ymd:
                totals = {int(k): float(v) for k, v in (blob.get("totals") or {}).items()}
        except Exception:
            pass
        _BEAT["ymd"] = ymd
        _BEAT["totals"] = totals
        return totals


def _beat_series(totals: Dict[int, float]) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    for i in range(BUCKETS):
        cur = totals.get(i)
        if cur is None:
            out.append(None)
            continue
        prev = float(totals.get(i - 1) or 0.0)
        out.append(round(max(0.0, cur - prev), 1))
    return out


def _beat_read(ymd: str) -> List[Optional[float]]:
    """The recorded bars of a finished session, without adding a sample."""
    return _beat_series(_beat_load(ymd))


def _beat_sample(ymd: str, minute: int, total_v: float) -> List[Optional[float]]:
    idx = int((minute - OPEN_MINUTE) // BUCKET)
    totals = _beat_load(ymd)
    if 0 <= idx < BUCKETS and total_v > 0:
        with _BEAT_LOCK:
            if total_v > float(totals.get(idx) or 0.0):
                totals[idx] = round(total_v, 1)
            now = time.time()
            if now - float(_BEAT.get("saved") or 0.0) > 60.0:
                _BEAT["saved"] = now
                try:
                    os.makedirs(os.path.dirname(BEAT_PATH), exist_ok=True)
                    with open(BEAT_PATH, "w", encoding="utf-8") as fh:
                        json.dump({"ymd": ymd, "totals": {str(k): v for k, v in totals.items()}}, fh)
                except Exception:
                    pass
    return _beat_series(totals)


class MoneyFlowEngine:
    _instance = None

    def __init__(self):
        self._cached_board = None
        self._cached_at = 0.0
        self._cache_ttl = 15.0

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = MoneyFlowEngine()
        return cls._instance

    # ------------------------------------------------------------------ board

    def _build_board(self) -> Dict[str, Any]:
        snap = session_data.snapshot()
        session = snap["session"]
        last_ymd = f"{str(session)[:4]}-{str(session)[4:6]}-{str(session)[6:]}"

        now = _ist_now()
        today_ymd = now.strftime("%Y-%m-%d")
        minute = now.hour * 60 + now.minute
        live = _market_open()
        as_of_ms = int(now.timestamp() * 1000)
        as_of_label = now.strftime("%H:%M:%S")
        stale_session = False
        # share of the session elapsed, so a live pace reads "versus a normal day
        # by this time" instead of versus a full day still to come
        elapsed = min(1.0, max(0.02, (minute - OPEN_MINUTE) / float(CLOSE_MINUTE - OPEN_MINUTE)))
        if not live:
            elapsed = 1.0
            # the board then describes one published session, not "now": stamp
            # it with that session's own close. It used to carry the current
            # clock, so an evening visit labelled Monday's file as if it were
            # this minute's market.
            try:
                y, m, d = (int(x) for x in last_ymd.split("-"))
                close_dt = datetime.datetime(y, m, d, CLOSE_MINUTE // 60, CLOSE_MINUTE % 60)
                as_of_ms = int(close_dt.timestamp() * 1000)
                as_of_label = f"{CLOSE_MINUTE // 60:02d}:{CLOSE_MINUTE % 60:02d}"
            except Exception:
                pass
            stale_session = last_ymd != today_ymd

        # previous session, for the real "vs yesterday" comparison
        panel = session_data._load()
        p_df = panel["df"]
        p_sec_map = panel["sectors"]
        p_sessions = sorted(p_df["DATE_INT"].unique())
        prev_by_sector: Dict[str, Dict[str, float]] = {}
        prev_total_v = 0.0
        if len(p_sessions) > 1:
            prev_day = p_df[p_df["DATE_INT"] == p_sessions[-2]]
            for prow in prev_day.itertuples(index=False):
                full = p_sec_map.get(str(prow.SYMBOL).upper()) or "NIFTY 500"
                slot = prev_by_sector.setdefault(full, {"v": 0.0, "c": 0.0, "p": 0.0, "n": 0})
                tov = float(prow.turnover_cr or 0.0)
                slot["v"] += tov
                prev_total_v += tov
                slot["c"] += float(prow.ret) * tov if prow.ret == prow.ret else 0.0
                pace = prow.pace
                slot["p"] += float(pace) if pace == pace else 1.0
                slot["n"] += 1

        # ---- per stock rows -------------------------------------------------
        symbols = list(snap["stocks"].keys())
        symbols.sort(key=lambda s: snap["stocks"][s]["turnover_cr"], reverse=True)
        quotes = _live_quotes(symbols) if live else {}

        stocks_out: Dict[str, Any] = {}
        avg20_v: Dict[str, float] = {}
        for sym in symbols:
            st = snap["stocks"][sym]
            sid = _slug(st["sector"])
            turnover = float(st["turnover_cr"] or 0.0)
            pace = float(st["pace"] or 1.0)
            deliv: Optional[float] = float(st["deliv_pct"] or 0.0)
            chg = float(st["chg"] or 0.0)
            # the 20-session normal traded value, in rupees, at the last close
            normal_v = (turnover / pace) if pace > 0 else turnover
            avg20_v[sym] = normal_v

            aq = quotes.get(sym) or {}
            ltp = float(aq.get("ltp") or aq.get("last_price") or 0.0)
            live_vol = float(aq.get("volume") or aq.get("volume_traded") or 0.0)
            if live and ltp > 0 and live_vol > 0:
                # today's traded value, and the same value against what this stock
                # normally does by this point of the session
                live_turnover = round(live_vol * ltp / 1e7, 2)
                pace = round(live_turnover / max(1e-9, normal_v * elapsed), 2)
                chg = round(float(aq.get("changePercent") or aq.get("pChange") or chg), 2)
                turnover = live_turnover
                deliv = None  # NSE publishes delivery after the close

            # `b` is the buyers' share of classified volume and nothing else.
            # It used to carry the delivery percentage on a closed session, which
            # is a different quantity: the page then showed delivery (usually
            # mid-50s) under a "buyers' share" label. Delivery stays in `deliv`,
            # and the tape below fills `b` where it has real samples.
            b_share: Optional[float] = None
            net = None

            stocks_out[sym] = {
                "sym": sym,
                "k": sid,
                "v": round(turnover, 2),
                "c": chg,
                "p": pace,
                "b": b_share,
                "n": net,
                "p5": None,
                "v5": None,
                "chg": chg,
                "deliv": deliv,
                "turnover": round(turnover, 2),
                "ltp": round(ltp, 2) if ltp > 0 else float(st["close"]),
                "live": bool(live and ltp > 0 and live_vol > 0),
            }

        # ---- sector roll-up (value weighted, real members only) -------------
        sectors: List[Dict[str, Any]] = []
        for sec in snap["sectors"]:
            sid = _slug(sec["full"])
            members = [stocks_out[s["sym"]] for s in snap["stocks"].values()
                       if s["sector"] == sec["full"] and s["sym"] in stocks_out]
            if not members:
                continue
            total_v = sum(m["v"] for m in members)
            if total_v <= 0:
                continue
            chg = sum(m["c"] * m["v"] for m in members) / total_v
            normal_v = sum(avg20_v.get(m["sym"], m["v"]) for m in members) * (elapsed if live else 1.0)
            pace = total_v / max(1e-9, normal_v)
            known = [m for m in members if m["b"] is not None]
            deliv = (sum(m["b"] * m["v"] for m in known) / max(1e-9, sum(m["v"] for m in known))
                     if len(known) == len(members) else None)
            net = round(sum(m["n"] for m in members), 2) if deliv is not None else None

            prev = prev_by_sector.get(sec["full"])
            prev_v = round(prev["v"], 1) if prev else None
            prev_chg = round(prev["c"] / max(1e-9, prev["v"]), 2) if prev and prev["v"] else None
            prev_pace = round(prev["p"] / max(1, prev["n"]), 2) if prev else None
            share_now = (total_v / max(1e-9, sum(s["v"] for s in stocks_out.values()))) * 100.0
            share_prev = ((prev_v / prev_total_v) * 100.0) if prev_v and prev_total_v else None

            top_p = [m["sym"] for m in sorted(members, key=lambda m: m["c"], reverse=True)[:5]]
            top_v = [m["sym"] for m in sorted(members, key=lambda m: m["v"], reverse=True)[:5]]

            sectors.append({
                "id": sid,
                "name": _label(sec["name"]),
                "v": round(total_v, 1),
                "p": round(pace, 2),
                "c": round(chg, 2),
                "b": round(deliv, 1) if deliv is not None else None,
                "n": net,
                "y": prev_pace,
                "yv": prev_v,
                "yc": prev_chg,
                "s15": round(share_now - share_prev, 2) if share_prev is not None else None,
                "topP": top_p,
                "topV": top_v,
            })
        sectors.sort(key=lambda s: s["v"], reverse=True)

        total_mkt_v = sum(s["v"] for s in sectors)
        all_stocks = list(stocks_out.values())
        ups = [s for s in all_stocks if s["c"] > 0]
        dns = [s for s in all_stocks if s["c"] <= 0]

        def top(items: List[Dict[str, Any]], key: str, n: int) -> List[str]:
            return [s["sym"] for s in sorted(items, key=lambda x: float(x[key] or 0.0), reverse=True)[:n]]

        # one representative per sector first, so every sector connects to a stock
        sec_ups: List[str] = []
        sec_dns: List[str] = []
        for sec in sectors:
            su = [s for s in ups if s["k"] == sec["id"]]
            sd = [s for s in dns if s["k"] == sec["id"]]
            if su:
                sec_ups.append(sorted(su, key=lambda s: s["p"] or 0.0, reverse=True)[0]["sym"])
            if sd:
                sec_dns.append(sorted(sd, key=lambda s: s["p"] or 0.0, reverse=True)[0]["sym"])

        # the "who is pushing" column is drawn one label per row, so keep it to
        # what fits without labels colliding
        ups_p = list(dict.fromkeys(sec_ups + top(ups, "p", 40)))[:7]
        dns_p = list(dict.fromkeys(sec_dns + top(dns, "p", 40)))[:6]
        ups_v = top(ups, "v", 7)
        dns_v = top(dns, "v", 6)

        # ---- 5-minute stats -------------------------------------------------
        # value in the last 5-minute bar, that bar against the same slot on the
        # previous days, and the share of the session's volume that printed in
        # up-closing bars - the buyer-led share behind the net figures.
        # genuinely unusual = trading at least twice its normal pace. The page
        # ranks these on the 5-minute pace, so the list is rebuilt below once
        # the tape has enough samples; until then it ranks on the session pace.
        def pace_key(s: Dict[str, Any]) -> float:
            return float(s.get("p5") or s.get("p") or 0.0)

        unusual = [s["sym"] for s in sorted(all_stocks, key=lambda s: float(s["p"] or 0.0), reverse=True)
                   if (s["p"] or 0.0) >= 2.0][:12]

        _tape_start()
        if live:
            _tape_append(quotes)

        _TAPE_WATCH[:] = list(dict.fromkeys(
            unusual + ups_p + dns_p + ups_v + dns_v + top(all_stocks, "v", 10)))[:40]
        if live:
            _tape_seed_once()

        for s in all_stocks:
            got = _tape_stats(s["sym"], avg20_v.get(s["sym"], 0.0), float(s.get("v") or 0.0))
            if not got:
                continue
            s["p5"] = got.get("p5")
            s["v5"] = got.get("v5")
            if got.get("b") is not None:
                s["b"] = got["b"]
                s["n"] = round(s["v"] * (2.0 * got["b"] / 100.0 - 1.0), 2)

        # the two columns are "buyers pushing" and "sellers pushing", so each
        # keeps only the names whose sampled share agrees with that side; their
        # net is positive on the buy side and negative on the sell side
        up_side = [sym for sym in ups_p
                   if (stocks_out.get(sym) or {}).get("b") is None
                   or (stocks_out[sym] or {}).get("b") >= 50]
        dn_side = [sym for sym in dns_p
                   if (stocks_out.get(sym) or {}).get("b") is None
                   or (stocks_out[sym] or {}).get("b") < 50]
        ups_p = up_side or ups_p
        dns_p = dn_side or dns_p

        # a sector's buyer share is the value-weighted share of the members we
        # actually sampled, and its net is the sum of their nets
        for sec in sectors:
            done = [stocks_out[sym] for sym in unusual + ups_p + dns_p + ups_v + dns_v
                    if sym in stocks_out and stocks_out[sym]["k"] == sec["id"]
                    and stocks_out[sym]["b"] is not None]
            if not done:
                continue
            wsum = sum(m["v"] for m in done)
            sec["b"] = round(sum(m["b"] * m["v"] for m in done) / max(1e-9, wsum), 1)
            sec["n"] = round(sum(m["n"] for m in done if m["n"] is not None), 1)

        # ---- rolling windows: the 15-minute and hour tabs ---------------------
        WINS = (15, 60)
        for s in all_stocks:
            ww: Dict[str, Any] = {}
            for mins in WINS:
                got = _tape_window(s["sym"], mins, avg20_v.get(s["sym"], 0.0),
                                   float(s.get("v") or 0.0))
                if got:
                    ww[str(mins)] = got
            if ww:
                s["w"] = ww

        def window_roll(members: List[Dict[str, Any]], mins: int) -> Optional[Dict[str, Any]]:
            k = str(mins)
            # pace needs the same names above and below the line: a name with no
            # 20-session average cannot be compared with its normal
            part = [m for m in members
                    if (m.get("w") or {}).get(k) and avg20_v.get(m["sym"], 0.0) > 0]
            if not part:
                return None
            tv = sum(m["w"][k][0] for m in part)
            if tv <= 0:
                return None
            known = [m for m in part if m["w"][k][2] is not None]
            bw = (sum(m["w"][k][2] * m["w"][k][0] for m in known)
                  / max(1e-9, sum(m["w"][k][0] for m in known))) if known else None
            nv = sum((avg20_v.get(m["sym"], 0.0) / BUCKETS) * (mins / 5.0) for m in part)
            cw = sum((m["w"][k][4] or 0.0) * m["w"][k][0] for m in part) / tv
            return {"v": round(tv, 1), "p": round(tv / nv, 2) if nv > 0 else None,
                    "b": round(bw, 1) if bw is not None else None, "c": round(cw, 2)}

        for sec in sectors:
            sw: Dict[str, Any] = {}
            for mins in WINS:
                got = window_roll([m for m in all_stocks if m["k"] == sec["id"]], mins)
                if got:
                    sw[str(mins)] = got
            if sw:
                sec["w"] = sw

        market_w: Dict[str, Any] = {}
        for mins in WINS:
            k = str(mins)
            # a window covering a sliver of the universe would understate the
            # market, so it stays missing (the page says it is still collecting)
            covered = sum(1 for m in all_stocks
                          if (m.get("w") or {}).get(k) and avg20_v.get(m["sym"], 0.0) > 0)
            if covered < 0.3 * max(1, len(all_stocks)):
                continue
            got = window_roll(all_stocks, mins)
            if got:
                market_w[k] = got

        # until the tape is old enough, s15 is unknown: the previous field meant
        # "versus the previous session" and the card labels it 15 minutes
        if "15" not in market_w:
            for sec in sectors:
                sec["s15"] = None

        # points of the market's trading each sector gained over 15 minutes
        m15 = market_w.get("15")
        if m15 and 0 < m15["v"] < total_mkt_v:
            base_total = total_mkt_v - m15["v"]
            for sec in sectors:
                s15v = ((sec.get("w") or {}).get("15") or {}).get("v")
                if not s15v or base_total <= 0 or sec["v"] <= s15v:
                    continue
                share_now = sec["v"] / max(1e-9, total_mkt_v) * 100.0
                share_prev = (sec["v"] - s15v) / base_total * 100.0
                sec["s15"] = round(share_now - share_prev, 1)

        firsts = [a[0][0] for a in _TAPE.values() if a]
        first_ts = min(firsts) if firsts else None
        win_ready: Dict[str, Any] = {}
        for mins in WINS:
            win_ready[str(mins)] = (int((first_ts + mins * 60) * 1000)
                                    if first_ts and time.time() - first_ts < mins * 60 else None)

        wl: Dict[str, Any] = {}
        for mins in WINS:
            k = str(mins)
            ups_w = [m for m in all_stocks if (m.get("w") or {}).get(k) and (m["c"] or 0) > 0]
            dns_w = [m for m in all_stocks if (m.get("w") or {}).get(k) and (m["c"] or 0) <= 0]
            ups_w.sort(key=lambda m: m["w"][k][1] or 0.0, reverse=True)
            dns_w.sort(key=lambda m: m["w"][k][1] or 0.0, reverse=True)
            up_side_w = ([m["sym"] for m in ups_w if (m["w"][k][2] or 0) >= 50][:7]
                         or [m["sym"] for m in ups_w][:7])
            dn_side_w = ([m["sym"] for m in dns_w if (m["w"][k][2] or 100) < 50][:6]
                         or [m["sym"] for m in dns_w][:6])
            by_val = [m["sym"] for m in sorted(ups_w + dns_w, key=lambda m: m["w"][k][0],
                                               reverse=True)]

            def wsum(syms: List[str]) -> Optional[float]:
                vals = [stocks_out[x]["w"][k][3] for x in syms
                        if x in stocks_out and (stocks_out[x].get("w") or {}).get(k)
                        and stocks_out[x]["w"][k][3] is not None]
                return round(sum(vals), 1) if vals else None

            wl["w" + k] = {"upsP": up_side_w, "upsV": by_val[:7], "dnsP": dn_side_w,
                           "dnsV": by_val[:6],
                           "sum": {"upsP": wsum(up_side_w), "upsV": wsum(by_val[:7]),
                                   "dnsP": wsum(dn_side_w), "dnsV": wsum(by_val[:6])}}

        pm_up_p = top(ups, "p", 15)
        pm_dn_p = top(dns, "p", 15)
        pm_top_v = top(all_stocks, "v", 15)
        pm_p = list(dict.fromkeys(pm_up_p + pm_dn_p + pm_top_v))[:40]
        pm_up_v = top(ups, "v", 15)
        pm_dn_v = top(dns, "v", 15)
        pm_top_p = top(all_stocks, "p", 15)
        pm_v = list(dict.fromkeys(pm_up_v + pm_dn_v + pm_top_p))[:40]

        # re-rank the unusual list on the 5-minute pace where we have bars
        unusual.sort(key=lambda sym: pace_key(stocks_out.get(sym) or {}), reverse=True)

        def net_sum(syms: List[str]) -> Optional[float]:
            """Net for the listed names; names without a buyer share are left out
            rather than counted as zero."""
            vals = [stocks_out[s]["n"] for s in syms if s in stocks_out and stocks_out[s]["n"] is not None]
            return round(sum(vals), 1) if vals else None

        # the market's buyer share comes from the names sampled with fresh
        # quotes, not from every name in the pool: a cached quote repeats, so its
        # interval carries no direction at all
        watched = list(dict.fromkeys(unusual + ups_p + dns_p + ups_v + dns_v))
        sect_b = [stocks_out[sym] for sym in watched
                  if sym in stocks_out and stocks_out[sym].get("b") is not None]
        normal_total = sum(avg20_v.get(s["sym"], s["v"]) for s in all_stocks) * (elapsed if live else 1.0)
        market_b = (round(sum(s["b"] * s["v"] for s in sect_b) / max(1e-9, sum(s["v"] for s in sect_b)), 1)
                    if sect_b else None)
        market = {
            "v": round(total_mkt_v, 1),
            "base_v": round(total_mkt_v, 1),
            "p": round(total_mkt_v / max(1e-9, normal_total), 2),
            "c": round(sum(s["c"] * s["v"] for s in sectors) / max(1e-9, total_mkt_v), 2),
            "b": market_b,
            # the market's net is the sum of the sector nets, i.e. the sum of the
            # per-stock nets of the names that actually carry a share. Deriving
            # it from the all-name total would put a sampled share over the
            # whole book and print a number no row on the page supports.
            "n": (round(sum(x["n"] for x in sectors if x["n"] is not None), 1)
                  if any(x["n"] is not None for x in sectors) else None),
            "stocks": len(all_stocks),
            "w": market_w,
        }

        if live:
            beat_v = _beat_sample(today_ymd, minute, total_mkt_v)
        else:
            # after the close the bars recorded during the session are still the
            # session: read them back instead of publishing an empty curve
            beat_v = _beat_read(today_ymd) if not stale_session else [None] * BUCKETS

        top_sec = max(sectors, key=lambda s: s["p"] or 0.0) if sectors else None
        worst_sec = min(sectors, key=lambda s: s["s15"] if s["s15"] is not None else 0.0) if sectors else None
        narr_bits: List[str] = []
        if top_sec is not None:
            narr_bits.append(f"{top_sec['name']} is trading {top_sec['p']:.2f}x its normal pace "
                             f"on Rs {top_sec['v']:,.0f} cr.")
        if unusual:
            us = stocks_out[unusual[0]]
            narr_bits.append(f"{us['sym']} is the busiest of them at {us['p']:.1f}x normal, "
                             f"{us['c']:+.2f}% {'today' if live else 'on the session'}.")
        shifted = [x for x in sectors if x.get("s15") is not None]
        if shifted:
            up_shift = max(shifted, key=lambda x: x["s15"])
            dn_shift = min(shifted, key=lambda x: x["s15"])
            if up_shift["s15"] > 0:
                narr_bits.append(f"In the last 15 minutes {up_shift['name']} took "
                                 f"{up_shift['s15']:.1f} points more of the market's trading "
                                 f"than the 15 minutes before.")
            if dn_shift["s15"] < 0 and dn_shift is not up_shift:
                narr_bits.append(f"{dn_shift['name']} gave up {abs(dn_shift['s15']):.1f} points.")
        if live and market["b"] is None:
            narr_bits.append("No classified samples yet, so buyers' share and net buy/sell stay blank.")
        if stale_session:
            narr_bits.append(f"The exchange file for {today_ymd} has not landed yet, "
                             f"so this is the last published session, {last_ymd}.")

        board = {
            "state": "live" if live else "closed",
            "sessionYmd": today_ymd if live else last_ymd,
            "asOf": as_of_ms,
            "asOfLabel": as_of_label,
            "winReady": win_ready,
            "minute": minute if live else CLOSE_MINUTE,
            "open": OPEN_MINUTE,
            "close": CLOSE_MINUTE,
            "sectors": sectors,
            "stocks": stocks_out,
            "whales": [],
            "beat": {
                "open": OPEN_MINUTE,
                "close": CLOSE_MINUTE,
                "step": BUCKET,
                "v": beat_v,
                "b": _beat_buy_tape(),
                "vy": [None] * BUCKETS,
            },
            "order": {
                "today": {
                    "p": [s["id"] for s in sorted(sectors, key=lambda s: s["p"] or 0.0, reverse=True)],
                    "v": [s["id"] for s in sorted(sectors, key=lambda s: s["v"], reverse=True)],
                },
            },
            "lists": {
                "upsP": ups_p,
                "upsV": ups_v,
                "dnsP": dns_p,
                "dnsV": dns_v,
                "pmP": pm_p,
                "pmV": pm_v,
                "byPace": top(all_stocks, "p", 60),
                "byValue": top(all_stocks, "v", 60),
                "unusual": unusual,
                "sum": {
                    "upsP": net_sum(ups_p),
                    "upsV": net_sum(ups_v),
                    "dnsP": net_sum(dns_p),
                    "dnsV": net_sum(dns_v),
                },
                **wl,
            },
            "market": market,
            "narr": " ".join(narr_bits),
            "basis": ("today: traded qty x last price and pace vs the 20-session average "
                      "(live feed)" if live else
                      "bhavcopy session: traded value, change, 20-session volume pace, delivery share"),
            "source": "Angel One live quotes + NSE bhavcopy panel" if live else "NSE bhavcopy + delivery (stored panel)",
        }
        return board

    def get_live_board(self, advance: bool = False) -> Dict[str, Any]:
        now = time.time()
        if self._cached_board is None or now - self._cached_at > self._cache_ttl:
            self._cached_board = self._build_board()
            self._cached_at = now
        return self._cached_board

    def get_board(self) -> Dict[str, Any]:
        cost = coins_wallet.MONEY_FLOW_COST
        info = coins_wallet.pass_info("money_flow", cost)
        # Never block user in the trading terminal
        board = self.get_live_board(advance=False)
        return {
            "success": True,
            "locked": False,
            "hasAccess": True,
            "unlocked": True,
            "cost": cost,
            "pass": info,
            "board": board,
        }

    def get_stock_card(self, symbol: str) -> Dict[str, Any]:
        board = self.get_board()["board"]
        stk = board["stocks"].get(symbol.upper())
        if not stk:
            return {"success": False, "error": "unknown_symbol", "symbol": symbol}

        df = session_data._load()["df"]
        hist = (df[df["SYMBOL"].str.upper() == symbol.upper()]
                .sort_values("DATE_INT").tail(75))
        bars = [round(float(v or 0), 2) for v in hist["turnover_cr"].tolist()]
        buyers = [round(float(v or 0), 1) for v in hist["DELIV_PER"].fillna(0).tolist()]
        return {
            "success": True,
            "card": {
                "bars": bars,
                "buyers": buyers,
                "row": stk,
                "basis": "last 75 sessions: traded value (Rs cr) and delivery %",
            },
        }

    def get_replay(self) -> Dict[str, Any]:
        hist = session_data.history_returns([0, 5, 10])
        snapshots = {}
        for offset, label in ((10, "10 days ago"), (5, "5 days ago"), (0, "last session")):
            entry = hist.get(offset)
            if not entry:
                continue
            snapshots[label] = {
                "sec": {_slug(k): {"v": v["v"], "p": v["p"], "b": None, "c": v["p"]}
                        for k, v in entry["sectors"].items()}
            }
        return {
            "success": True,
            "replay": {
                "timeline": list(snapshots.keys()),
                "snapshots": snapshots,
                "basis": "sector aggregates from stored sessions (not intraday)",
            },
        }

    def get_stocks_batch(self, symbols: str = "") -> Dict[str, Any]:
        board = self.get_board()["board"]
        all_stocks = board.get("stocks", {})
        if not symbols:
            return {"success": True, "stocks": all_stocks}
        sym_list = [s.strip().upper() for s in symbols.split(",") if s.strip()]
        filtered = {s: all_stocks[s] for s in sym_list if s in all_stocks}
        return {"success": True, "stocks": filtered}


money_flow_engine = MoneyFlowEngine.get_instance()
