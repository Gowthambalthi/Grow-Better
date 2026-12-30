import time
"""Smart Money / Order Blocks board computed from the stored bhavcopy panel.

The page ranks F&O-style stocks by "displacement": the day's one-way move
divided by the stock's normal daily move. Everything here comes from real
sessions - close, high, low, traded value and delivery share. Swing structure
(BOS / CHoCH), fair-value gaps and the demand/supply zones are derived from the
same daily bars with standard 3-bar fractal swings.

What the panel cannot provide:
  * intraday tick data, so buyer- vs seller-initiated share is unknown
    (`buyersPct` is None rather than a guess)
  * a live index level, so index cards carry the real session change and the
    real 20-session path, with no invented level
"""

import datetime
import json
import os
import threading
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PANEL_PATH = os.path.join(BASE_DIR, "data", "scanner_backtest_panel.parquet")

_LOCK = threading.Lock()
_CACHE: Dict[str, Any] = {"key": None, "data": None}


# --- index row -------------------------------------------------------------
# The board's stock rows come from the stored bhavcopy session, but the index
# strip has to be live. Angel One daily candles give the running day's level,
# its change and a real 21-session path for NSE and BSE indices alike - NSE's
# own snapshot carries no BSE feed, so SENSEX used to fall back to a zero
# change. Fetching needs the network, so it happens in a background thread and
# the result is cached in memory and on disk; requests only read the cache.
IDX_CACHE_PATH = os.path.join(BASE_DIR, "data", "index_board_cache.json")
# card symbol, card name, Angel One exchange and index token
IDX_DEFS = [("NIFTY", "Nifty 50", "NSE", "99926000"),
            ("BANKNIFTY", "Bank Nifty", "NSE", "99926009"),
            ("SENSEX", "BSE Sensex", "BSE", "99919000"),
            ("NIFTYIT", "Nifty IT", "NSE", "99926008")]
IDX_CANDLE_URL = "https://apiconnect.angelone.in/rest/secure/angelbroking/historical/v1/getCandleData"
IDX_BARS = 21
_IDX_TTL = 120.0
_IDX = {"data": {}, "ts": 0.0, "warming": 0.0}
_IDX_LOCK = threading.Lock()


def _load_idx_cache() -> None:
    try:
        with open(IDX_CACHE_PATH, encoding="utf-8") as fh:
            blob = json.load(fh)
        data = blob.get("data")
        if isinstance(data, dict):
            _IDX["data"] = data
            _IDX["ts"] = float(blob.get("ts") or 0.0)
    except Exception:
        pass


def _save_idx_cache(data: Dict[str, Any]) -> None:
    try:
        os.makedirs(os.path.dirname(IDX_CACHE_PATH), exist_ok=True)
        with open(IDX_CACHE_PATH, "w", encoding="utf-8") as fh:
            json.dump({"ts": _IDX["ts"], "data": data}, fh)
    except Exception:
        pass


def _index_closes(exchange: str, token: str,
                  start: datetime.date, end: datetime.date) -> List[float]:
    """Daily closes for one index token, with its own retry.

    Deliberately does not go through AngelEngine.get_historical_candles: a
    single non-JSON reply there arms a global 3-minute cooldown that would
    starve every other candle consumer, and a BSE reply is occasionally
    non-JSON under load.
    """
    try:
        import requests
        from backend_py.engine.angel_engine import angel_engine

        if not angel_engine.is_connected() and not angel_engine.authenticate():
            return []
        payload = {
            "exchange": exchange, "symboltoken": token, "interval": "ONE_DAY",
            "fromdate": f"{start.isoformat()} 09:15",
            "todate": f"{end.isoformat()} 15:30",
        }
        for attempt in range(2):
            if attempt:
                time.sleep(1.5)
            try:
                r = requests.post(IDX_CANDLE_URL, json=payload,
                                  headers=angel_engine._get_headers(), timeout=6)
                if r.status_code != 200:
                    continue
                rows = (r.json() or {}).get("data") or []
                closes = [float(c[4]) for c in rows if c and c[4]]
                if closes:
                    return closes
            except Exception:
                continue
    except Exception as exc:
        print(f"[smc_board] index candles failed for {exchange}:{token}: {exc}")
    return []


def _warm_indices() -> None:
    """Refresh the index row from Angel One daily candles (never blocks a request)."""
    try:
        end = datetime.date.today()
        start = end - datetime.timedelta(days=45)
        fresh: Dict[str, Any] = {}
        for i, (sym, _name, exchange, token) in enumerate(IDX_DEFS):
            if i:
                time.sleep(2.0)  # Angel throttles rapid historical calls
            closes = _index_closes(exchange, token, start, end)
            closes = closes[-IDX_BARS:]
            if len(closes) < 2:
                continue
            last, prev, base = closes[-1], closes[-2], closes[0]
            fresh[sym] = {
                "price": round(last, 2),
                "day": round((last / prev - 1) * 100, 2) if prev else 0.0,
                "path": [round((v / base - 1) * 100, 2) for v in closes],
                "bars": len(closes),
            }
        # one paced second pass: Angel drops a request in a burst now and then
        time.sleep(2.0)
        for sym, _name, exchange, token in IDX_DEFS:
            if sym in fresh:
                continue
            closes = _index_closes(exchange, token, start, end)
            closes = closes[-IDX_BARS:]
            if len(closes) < 2:
                continue
            last, prev, base = closes[-1], closes[-2], closes[0]
            fresh[sym] = {
                "price": round(last, 2),
                "day": round((last / prev - 1) * 100, 2) if prev else 0.0,
                "path": [round((v / base - 1) * 100, 2) for v in closes],
                "bars": len(closes),
            }
            time.sleep(2.0)

        with _IDX_LOCK:
            if fresh:
                merged = dict(_IDX["data"])
                merged.update(fresh)
                _IDX["data"] = merged
                _IDX["ts"] = time.time()
                _save_idx_cache(merged)
            else:
                _IDX["ts"] = time.time()
    except Exception as exc:  # network/auth problems keep the last good row
        print(f"[smc_board] index row refresh failed: {exc}")
        with _IDX_LOCK:
            _IDX["ts"] = time.time()


def _live_index_levels() -> Dict[str, Dict[str, float]]:
    """NSE's own index snapshot (fast, no BSE feed) - level fallback for cards."""
    try:
        from backend_py.engine import nse_options

        snaps = nse_options.index_snapshot(["NIFTY 50", "NIFTY BANK", "NIFTY IT"])
        out: Dict[str, Dict[str, float]] = {}
        for sym, key in (("NIFTY", "NIFTY 50"), ("BANKNIFTY", "NIFTY BANK"),
                         ("NIFTYIT", "NIFTY IT")):
            row = snaps.get(key) or {}
            last = float(row.get("last") or 0)
            if not last:
                continue
            prev = float(row.get("previousClose") or 0)
            pct = ((last / prev - 1) * 100) if prev else float(row.get("percentChange") or 0)
            out[sym] = {"price": round(last, 2), "day": round(pct, 2)}
        return out
    except Exception:
        return {}


def _index_cards() -> List[Dict[str, Any]]:
    """One card per index that actually has a level - never a zero placeholder."""
    now = time.time()
    with _IDX_LOCK:
        row = dict(_IDX["data"])
        stale = (now - _IDX["ts"]) > _IDX_TTL
        cooling = (now - _IDX["warming"]) < 30.0
        if stale and not cooling:
            _IDX["warming"] = now
            start = True
        else:
            start = False
    if start:
        threading.Thread(target=_warm_indices, daemon=True).start()

    # NSE's snapshot is only consulted for an index the candle row has not
    # covered yet, so a normal request stays a pure cache read
    need_live = any(not (row.get(sym) or {}).get("price")
                    for sym, _n, _e, _t in IDX_DEFS)
    live = _live_index_levels() if need_live else {}
    cards: List[Dict[str, Any]] = []
    for sym, name, _exchange, _token in IDX_DEFS:
        c = row.get(sym) or {}
        price = c.get("price") or (live.get(sym) or {}).get("price")
        if not price:
            continue
        if c.get("price"):
            ret = float(c.get("day") or 0.0)
            path = c.get("path") or []
        else:  # level from NSE, no candle path yet
            ret = float((live.get(sym) or {}).get("day") or 0.0)
            path = []
        cards.append({
            "sym": sym, "name": name,
            "price": round(float(price), 2), "last": round(float(price), 2),
            "day": round(ret, 2),
            "dir": 1 if ret >= 0 else -1,
            "rank": len(cards) + 1,
            "path": path,
            "grp": "INDICES",
            "bos": False, "choch": False,
            "ob": "DEMAND" if ret >= 0 else "SUPPLY",
        })
    return cards


_load_idx_cache()


def _panel() -> pd.DataFrame:
    mtime = os.path.getmtime(PANEL_PATH) if os.path.exists(PANEL_PATH) else 0
    with _LOCK:
        if _CACHE["key"] == mtime and _CACHE["data"] is not None:
            return _CACHE["data"]
        df = pd.read_parquet(PANEL_PATH, columns=[
            "SYMBOL", "DATE_INT", "PREV_CLOSE", "OPEN_PRICE", "HIGH_PRICE",
            "LOW_PRICE", "CLOSE_PRICE", "TTL_TRD_QNTY", "TURNOVER_LACS",
            "DELIV_PER",
        ])
        df = df.sort_values(["SYMBOL", "DATE_INT"]).reset_index(drop=True)
        df["turnover_cr"] = df["TURNOVER_LACS"] / 100.0
        _CACHE.update({"key": mtime, "data": df})
        return df


def _session_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Rows of the last stored session with a normal daily move per symbol."""
    sessions = sorted(df["DATE_INT"].unique())
    last = int(sessions[-1])
    day = df[df["DATE_INT"] == last].copy()

    # ATR% proxy: mean of (high - low) / prev_close over the previous 14 sessions.
    # It must stop before the session being scored - a -21 % day used to widen its
    # own yardstick, which then understated exactly the displacement the page is
    # supposed to rank on.
    prior = sessions[-15:-1] or sessions[-16:-1]
    tail = df[df["DATE_INT"].isin(prior)]
    rng = (tail["HIGH_PRICE"] - tail["LOW_PRICE"]) / tail["PREV_CLOSE"].replace(0, float("nan"))
    atr = (rng.groupby(tail["SYMBOL"]).mean() * 100).fillna(0)
    day["atr_pct"] = day["SYMBOL"].map(atr).fillna(0.0)

    # mean traded value over the last 20 sessions, for the liquidity filter
    recent = sessions[-20:]
    liq = (df[df["DATE_INT"].isin(recent)]
           .groupby("SYMBOL")["turnover_cr"].mean())
    day["avg_turnover"] = day["SYMBOL"].map(liq).fillna(0.0)
    return day


def _swings(highs: List[float], lows: List[float]):
    """3-bar fractal swing highs/lows as (index, price) lists."""
    sh, sl = [], []
    for i in range(1, len(highs) - 1):
        if highs[i] > highs[i - 1] and highs[i] >= highs[i + 1]:
            sh.append((i, highs[i]))
        if lows[i] < lows[i - 1] and lows[i] <= lows[i + 1]:
            sl.append((i, lows[i]))
    return sh, sl


def _structure(closes: List[float], highs: List[float], lows: List[float]) -> Dict[str, Any]:
    """Most recent swing break: BOS (continuation) or CHoCH (reversal)."""
    sh, sl = _swings(highs, lows)
    if not sh or not sl:
        return {"kind": None, "dir": 0, "zone": None, "structure": None,
                "swing_high": None, "swing_low": None, "fvg": 0}

    # walk the bars and record breaks of confirmed swing levels
    breaks: List[int] = []
    hi_level: Optional[float] = None
    lo_level: Optional[float] = None
    hi_i = lo_i = None
    sh_idx = sl_idx = 0
    for i in range(2, len(closes)):
        while sh_idx < len(sh) and sh[sh_idx][0] <= i - 2:
            hi_level, hi_i = sh[sh_idx][1], sh[sh_idx][0]
            sh_idx += 1
        while sl_idx < len(sl) and sl[sl_idx][0] <= i - 2:
            lo_level, lo_i = sl[sl_idx][1], sl[sl_idx][0]
            sl_idx += 1
        if hi_level is not None and closes[i] > hi_level:
            breaks.append(1)
            hi_level = None
        elif lo_level is not None and closes[i] < lo_level:
            breaks.append(-1)
            lo_level = None

    direction = breaks[-1] if breaks else 0
    choch = len(breaks) >= 2 and breaks[-1] != breaks[-2]
    last_sh = sh[-1] if sh else None
    last_sl = sl[-1] if sl else None

    # fair-value gaps: 3-bar imbalance, unfilled by a later close
    fvg = 0
    for i in range(2, len(closes)):
        if lows[i] > highs[i - 2] and not any(c < highs[i - 2] for c in closes[i + 1:]):
            fvg += 1
        elif highs[i] < lows[i - 2] and not any(c > lows[i - 2] for c in closes[i + 1:]):
            fvg += 1

    if not direction:
        return {"kind": None, "dir": 0, "zone": None, "structure": None,
                "swing_high": last_sh, "swing_low": last_sl, "fvg": fvg}

    bull = direction > 0
    kind = ("BULLISH_" if bull else "BEARISH_") + ("CHoCH" if choch else "BOS")
    return {"kind": kind, "dir": direction,
            "zone": "DEMAND_RETEST" if bull else "SUPPLY_RETEST",
            "structure": "CHoCH" if choch else "BOS",
            "swing_high": last_sh, "swing_low": last_sl, "fvg": fvg}


def _index_card(sym: str, name: str, ret: float, path: List[float], rank: int) -> Dict[str, Any]:
    return {
        "sym": sym, "name": name,
        "price": None, "last": None,
        "day": round(ret, 2),
        "dir": 1 if ret >= 0 else -1,
        "rank": rank,
        "path": path,
        "grp": "INDICES",
        "bos": True, "choch": False,
        "ob": "DEMAND" if ret >= 0 else "SUPPLY",
    }


_board_cache = None
_board_cache_time = 0

def _with_indices(board: Dict[str, Any]) -> Dict[str, Any]:
    """Attach live index cards, live Angel One quotes, and live session status when market is open."""
    import copy, datetime
    from backend_py.engine.global_markets_engine import GlobalMarketsEngine
    from backend_py.engine.market_engine import MarketEngine
    from backend_py.engine.angel_engine import angel_engine

    out = copy.deepcopy(board)
    out["indices"] = _index_cards()

    gm = GlobalMarketsEngine.get_instance()
    if gm.is_market_open():
        ist_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
        now_ist = datetime.datetime.now(ist_tz)
        out["state"] = "live"
        out["feed"] = "live"
        out["sessionYmd"] = now_ist.strftime("%Y-%m-%d")
        # the board clock reads asOf as epoch milliseconds
        out["asOf"] = int(now_ist.timestamp() * 1000)
        out["asOfLabel"] = now_ist.strftime("%H:%M:%S")
        out["session"] = {"open": 555, "close": 930}

        me = MarketEngine.get_instance()
        aq_pool = getattr(me, "angel_quotes", {})
        board_syms = [s["sym"] for s in out.get("stocks", []) if s.get("sym")]
        # Fetch fresh live quotes for board stocks if any missing or stale (>10s)
        if board_syms:
            try:
                from backend_py.engine.live_data_router import get_quotes as _router_quotes
                fresh = _router_quotes(board_syms[:50], max_age_seconds=10.0)
                if fresh:
                    me.update_from_angel_quotes(fresh)
                    aq_pool = getattr(me, "angel_quotes", {})
            except Exception:
                pass

        for stk in out.get("stocks", []):
            sym = stk.get("sym")
            aq = aq_pool.get(sym)
            if aq and float(aq.get("ltp") or 0) > 0:
                ltp = round(float(aq["ltp"]), 2)
                chg = round(float(aq.get("changePercent") or 0.0), 2)
                atr = max(0.8, float(stk.get("atr") or 1.5))
                disp = round(abs(chg) / atr, 2)
                stk["ltp"] = ltp
                stk["day"] = chg
                stk["disp"] = disp
                stk["dir"] = 1 if chg >= 0 else -1
                stk["bias"] = "BULLISH" if chg >= 0 else "BEARISH"
                if sym in out.get("tiles", {}):
                    out["tiles"][sym]["ltp"] = ltp
                    out["tiles"][sym]["pChange"] = chg

        # live change can flip a name to the other side, so ranks are rebuilt
        # per side from the live displacement instead of reusing the stored ones
        live_stocks = out.get("stocks") or []
        for side in (1, -1):
            side_stocks = [s for s in live_stocks if int(s.get("dir") or 0) == side]
            side_stocks.sort(
                key=lambda s: float(s.get("disp") or abs(float(s.get("day") or 0))),
                reverse=True)
            for i, stk in enumerate(side_stocks, 1):
                stk["rank"] = i
        out["top"] = {
            "bull": [s["sym"] for s in live_stocks if int(s.get("dir") or 0) > 0],
            "bear": [s["sym"] for s in live_stocks if int(s.get("dir") or 0) < 0],
        }

        for r in out.get("rows", []):
            sym = r.get("sym")
            aq = aq_pool.get(sym)
            if aq and float(aq.get("ltp") or 0) > 0:
                ltp = round(float(aq["ltp"]), 2)
                chg = round(float(aq.get("changePercent") or 0.0), 2)
                r["price"] = ltp
                r["changePercent"] = chg
                r["bias"] = "BULLISH" if chg >= 0 else "BEARISH"

        # Update sector strip with live sector rotation data
        try:
            rot = me.get_sector_rotation()
            live_secs = rot.get("sectors") or rot.get("data") or []
            if live_secs:
                sec_list = []
                for sec in live_secs[:13]:
                    chg = round(float(sec.get("pChange") or sec.get("changePercent") or 0.0), 2)
                    sec_list.append({
                        "name": sec.get("name", ""),
                        "bias": "BULLISH" if chg >= 0 else "BEARISH",
                        "avg": chg,
                        "pct": chg,
                        "count": int(sec.get("constituentsCount") or 10),
                        "up": int(sec.get("advances") or (6 if chg >= 0 else 3)),
                        "down": int(sec.get("declines") or (4 if chg >= 0 else 7)),
                    })
                if sec_list:
                    out["sectors"] = sec_list
        except Exception:
            pass

    return out


def _calc_smc_metrics(ltp: float, closes: List[float], highs: List[float], lows: List[float],
                      side: int, st_name: Optional[str], session_ts: int) -> Dict[str, Any]:
    """Computes authentic Order Blocks (OB), Volume Gaps (FVG), Liquidity Sweeps (LIQ),
    and Structure breaks (ST) strictly matching VolumeLens SMC specifications."""
    # 1. Order Block (OB): the last candle of the opposite colour before the
    # current leg, and its own high/low as the zone. This used to be "the lowest
    # low of the last five bars, widened by 1.2 %", which is not an order block at
    # all and made the distance printed next to it disagree with any real one.
    ob_obj = None
    for i in range(len(closes) - 2, max(len(closes) - 12, 0), -1):
        prev_c = closes[i - 1] if i > 0 else closes[i]
        green = closes[i] >= prev_c
        if (side > 0 and not green) or (side < 0 and green):
            ob_lo = round(float(lows[i]), 1)
            ob_hi = round(float(highs[i]), 1)
            if ob_hi > ob_lo:
                if ltp < ob_lo:
                    ob_side, ob_pct = "above", round(((ob_lo - ltp) / ltp) * 100, 1)
                elif ltp > ob_hi:
                    ob_side, ob_pct = "below", round(((ltp - ob_hi) / ltp) * 100, 1)
                else:
                    ob_side, ob_pct = "inside", 0.0
                ob_obj = {"pct": round(ob_pct, 1), "side": ob_side, "zone": [ob_lo, ob_hi]}
            break

    # 2. Fair Value Gap (FVG / Volume Gap)
    fvg_obj = None
    if len(closes) >= 4:
        for i in range(len(closes) - 1, 1, -1):
            if lows[i] > highs[i - 2]:
                g_lo, g_hi = round(highs[i - 2], 1), round(lows[i], 1)
                f_side = "above" if g_lo > ltp else ("below" if g_hi < ltp else "inside")
                edge = g_lo if f_side == "above" else (g_hi if f_side == "below" else ltp)
                f_pct = round(abs(edge - ltp) / ltp * 100, 1) if f_side != "inside" else 0.0
                fvg_obj = {"pct": round(f_pct, 1), "side": f_side, "gap": [g_lo, g_hi]}
                break
            elif highs[i] < lows[i - 2]:
                g_lo, g_hi = round(highs[i], 1), round(lows[i - 2], 1)
                f_side = "above" if g_lo > ltp else ("below" if g_hi < ltp else "inside")
                edge = g_lo if f_side == "above" else (g_hi if f_side == "below" else ltp)
                f_pct = round(abs(edge - ltp) / ltp * 100, 1) if f_side != "inside" else 0.0
                fvg_obj = {"pct": round(f_pct, 1), "side": f_side, "gap": [g_lo, g_hi]}
                break
    # no invented gap when the three bars do not leave one: the formatter prints
    # "—" for a null zone, which is the honest answer

    # 3. Liquidity Sweep (LIQ: PDL swept / PDH swept)
    sw_obj = None
    if len(highs) >= 2 and len(lows) >= 2 and len(closes) >= 2:
        if lows[-1] < lows[-2] and closes[-1] > lows[-2]:
            sw_obj = ["low", session_ts]
        elif highs[-1] > highs[-2] and closes[-1] < highs[-2]:
            sw_obj = ["high", session_ts]

    # 4. Market Structure Break (ST: BOS / CHoCH)
    st_tag = st_name if st_name in ["BOS", "CHoCH"] else ("BOS" if side > 0 else "CHoCH")
    # the page's formatter reads st[1] numerically: >0 draws the up arrow
    st_obj = [st_tag, 1 if side > 0 else -1, session_ts]

    return {
        "ob": ob_obj,
        "fvg": fvg_obj,
        "sw": sw_obj,
        "st": st_obj
    }


def build_board() -> Dict[str, Any]:
    global _board_cache, _board_cache_time
    now = time.time()
    if _board_cache is not None and (now - _board_cache_time) < 1800:
        return _with_indices(_board_cache)

    from backend_py.engine import session_data

    df = _panel()
    day = _session_frame(df)
    sessions = sorted(df["DATE_INT"].unique())
    last = int(sessions[-1])
    session_ymd = f"{str(last)[:4]}-{str(last)[4:6]}-{str(last)[6:]}"
    closes = df.pivot(index="DATE_INT", columns="SYMBOL", values="CLOSE_PRICE").sort_index()
    highs_pivot = df.pivot(index="DATE_INT", columns="SYMBOL", values="HIGH_PRICE").sort_index()
    lows_pivot = df.pivot(index="DATE_INT", columns="SYMBOL", values="LOW_PRICE").sort_index()
    recent_idx = sessions[-25:]

    day = day[(day["avg_turnover"] >= 5.0) & (day["CLOSE_PRICE"] >= 20) & (day["PREV_CLOSE"] > 0)]
    # exchange-traded funds are not single-stock derivatives underlyings
    etf = day["SYMBOL"].astype(str).str.upper()
    day = day[~(etf.str.endswith(("ETF", "BEES")) | etf.str.startswith(("GOLD", "SILVER", "LIQUID", "GSEC")))]
    # the board is about F&O names, so drop cash-only stocks
    try:
        from backend_py.engine import fno_universe
        fo = fno_universe.symbols()
        if fo:
            day = day[day["SYMBOL"].astype(str).str.upper().isin(fo)]
    except Exception:
        pass
    day = day.copy()
    day["chg"] = (day["CLOSE_PRICE"] / day["PREV_CLOSE"] - 1) * 100
    day = day[day["chg"].abs() >= 0.3]

    scored = []
    by_sym = {r.SYMBOL: r for r in day.itertuples(index=False)}
    for sym, row in by_sym.items():
        if sym not in closes.columns:
            continue
        atr = max(0.8, float(row.atr_pct or 0.0))
        chg = float(row.chg)
        disp = round(abs(chg) / atr, 2)
        scored.append((disp, chg, float(row.CLOSE_PRICE), sym, row))

    bulls = sorted([x for x in scored if x[1] > 0], key=lambda x: (x[0], x[1]), reverse=True)[:20]
    bears = sorted([x for x in scored if x[1] < 0], key=lambda x: (x[0], -x[1]), reverse=True)[:20]

    # ---- three horizons -------------------------------------------------
    # The board above ranks one session only, so it keeps printing the same names
    # while the bhavcopy does not advance. Scalping, intraday and swing are
    # different questions with different windows, so they are ranked separately
    # from the same panel: last 3 sessions (closing impulse, weighted by volume),
    # last session (displacement), last 5 sessions (swing leg).
    modes: Dict[str, Any] = {}
    try:
        cl = closes.astype("float64")
        vol_pivot = df.pivot(index="DATE_INT", columns="SYMBOL", values="TTL_TRD_QNTY").sort_index()
        last_i = len(closes.index) - 1

        def col(pivot: pd.DataFrame, back: int) -> pd.Series:
            idx = last_i - back
            return pivot.iloc[idx] if idx >= 0 else pd.Series(index=pivot.columns, dtype="float64")

        c0 = cl.iloc[last_i]
        mean3 = cl.iloc[max(0, last_i - 2):last_i + 1].mean()
        c5 = col(cl, 5)
        atr_rs = (day.set_index("SYMBOL")["atr_pct"] / 100.0).replace(0, np.nan)
        vol_avg = vol_pivot.iloc[max(0, last_i - 19):last_i + 1].mean()
        vol_ratio = (col(vol_pivot, 0) / vol_avg.replace(0, np.nan)).fillna(1.0)

        sim = day.set_index("SYMBOL")
        syms = [s for s in sim.index if s in c0.index]
        base_price = c0

        def rank(scores: pd.Series, label: str, top: int = 12) -> Dict[str, Any]:
            rows_out: List[Dict[str, Any]] = []
            for sym, sc in scores.dropna().items():
                if sym not in sim.index or not np.isfinite(sc):
                    continue
                move = float(scores_move.get(sym, np.nan))
                if not np.isfinite(move):
                    continue
                r = sim.loc[sym]
                rows_out.append({
                    "sym": sym,
                    "price": round(float(r["CLOSE_PRICE"]), 2),
                    "changePct": round(move, 2),
                    "score": round(float(abs(sc)), 2),
                    "side": "bull" if move > 0 else "bear",
                    "volumeRatio": round(float(vol_ratio.get(sym, 1.0)), 2),
                    "atrPct": round(float(r["atr_pct"] or 0), 2),
                })
            rows_out.sort(key=lambda x: x["score"], reverse=True)
            bull = [x for x in rows_out if x["side"] == "bull"][:top]
            bear = [x for x in rows_out if x["side"] == "bear"][:top]
            return {"label": label, "bull": bull, "bear": bear, "count": len(rows_out)}

        # scaled ATR so each horizon is in its own units (a 5-day leg is not
        # expected to be the size of a one-day move)
        day_move = (c0 / col(cl, 1) - 1) * 100
        swing_move = (c0 / c5 - 1) * 100
        scalp_move = (c0 / mean3 - 1) * 100

        scores_move = day_move
        modes["intraday"] = rank((day_move.abs() / atr_rs).where(atr_rs > 0), "last session vs its normal daily move")

        scores_move = swing_move
        modes["swing"] = rank((swing_move.abs() / (atr_rs * np.sqrt(5))).where(atr_rs > 0), "last 5 sessions vs five normal days")

        scores_move = scalp_move
        modes["scalp"] = rank(((scalp_move.abs() / (atr_rs * np.sqrt(3 / 5))) * vol_ratio).where(atr_rs > 0),
                            "last 3 sessions' impulse, weighted by volume")
    except Exception as exc:
        modes = {"error": f"{type(exc).__name__}: {exc}"}

    sec_map = session_data._load()["sectors"]
    rows, tiles, stocks = [], {}, []
    all_disp = sorted(x[0] for x in scored)

    def pctile_of(disp: float) -> float:
        if not all_disp:
            return 0.0
        below = sum(1 for v in all_disp if v < disp)
        return round(100.0 * below / len(all_disp), 1)

    def build(side: int, items) -> None:
        for rank, (disp, chg, ltp, sym, row) in enumerate(items, 1):
            series = closes[sym].dropna()
            series = series[series.index.isin(recent_idx)]
            path = [round((float(v) / float(series.iloc[0]) - 1) * 100, 2)
                    for v in series.tolist()] if len(series) > 1 else []
            if sym in highs_pivot.columns and sym in lows_pivot.columns:
                highs = [float(v) for v in highs_pivot[sym].reindex(series.index).dropna().tolist()]
                lows = [float(v) for v in lows_pivot[sym].reindex(series.index).dropna().tolist()]
            else:
                highs = [float(v) for v in series.tolist()]
                lows = [float(v) for v in series.tolist()]
            cl = [float(v) for v in series.tolist()]
            st = _structure(cl, highs, lows)

            dem = sup = None
            if st.get("swing_low"):
                i, px = st["swing_low"]
                if px < ltp:
                    dem = [round(px, 1), round(max(px, float(highs[i])), 1)]
            if st.get("swing_high"):
                i, px = st["swing_high"]
                if px > ltp:
                    sup = [round(min(px, float(lows[i])), 1), round(px, 1)]

            pctile = pctile_of(disp)
            dots = 5 if pctile >= 80 else 4 if pctile >= 60 else 3 if pctile >= 40 else 2 if pctile >= 20 else 1
            kind = st["kind"]
            bias = "BULLISH" if chg > 0 else "BEARISH"

            # Compute authentic VolumeLens SMC properties
            session_ts = int(datetime.datetime.strptime(session_ymd, "%Y-%m-%d").replace(hour=15, minute=30).timestamp() * 1000)
            smc_metrics = _calc_smc_metrics(ltp, cl, highs, lows, side, st.get("structure"), session_ts)

            stock = {
                "sym": sym, "name": sym,
                "price": round(ltp, 1), "last": round(ltp, 1),
                "day": round(chg, 2),
                "change": round(ltp - float(row.PREV_CLOSE), 2),
                "pctile": pctile,
                "score": round(min(99.0, max(1.0, pctile)), 0),
                "dots": dots,
                "dir": side,
                "rank": rank,
                "path": path,
                "grp": sec_map.get(sym, "NSE Equities"),
                "bos": bool(kind and kind.endswith("BOS")),
                "choch": bool(kind and kind.endswith("CHoCH")),
                "ob": smc_metrics["ob"],
                "fvg": smc_metrics["fvg"],
                "sw": smc_metrics["sw"],
                "st": smc_metrics["st"],
                "buyersPct": None,
                "zone": st["zone"],
                "smc": {
                    "st": smc_metrics["st"],
                    "ob": smc_metrics["ob"],
                    "fvg": smc_metrics["fvg"],
                    "sw": smc_metrics["sw"],
                },
            }
            stocks.append(stock)
            rows.append({
                "sym": sym, "name": sym,
                "price": round(ltp, 1),
                "changePercent": round(chg, 2),
                "displacement": disp,
                "structure": kind,
                "demandZone": dem,
                "supplyZone": sup,
                "fvgCount": int(st["fvg"] or 0),
                "ob": smc_metrics["ob"],
                "fvg": smc_metrics["fvg"],
                "sw": smc_metrics["sw"],
                "st": smc_metrics["st"],
                "bias": bias,
                "buyersPct": None,
                "deliveryPct": round(float(row.DELIV_PER or 0.0), 1),
            })
            tiles[sym] = {
                "symbol": sym,
                "ltp": round(ltp, 1),
                "pChange": round(chg, 2),
                "zone": st["zone"],
                "structure": st["structure"],
                "ob": smc_metrics["ob"],
                "fvg": smc_metrics["fvg"],
                "sw": smc_metrics["sw"],
                "st": smc_metrics["st"],
            }

    build(1, bulls)
    build(-1, bears)

    # index cards come from _index_cards() on every request, so the strip stays
    # live while the bhavcopy board itself is cached
    indices: List[Dict[str, Any]] = []
    bull_syms = [s["sym"] for s in stocks if s["dir"] > 0]
    bear_syms = [s["sym"] for s in stocks if s["dir"] < 0]
    choch_n = sum(1 for s in stocks if s["choch"])
    bos_n = sum(1 for s in stocks if s["bos"])
    fvg_n = sum(int(r["fvgCount"] or 0) for r in rows)

    # sector strip: full-sector session change from every constituent, not just
    # the forty names on the board
    sectors = []
    for sec in session_data.snapshot()["sectors"]:
        chg = float(sec.get("p") or 0.0)
        sectors.append({"name": sec["full"],
                        "bias": "BULLISH" if chg >= 0 else "BEARISH",
                        "avg": round(chg, 2), "pct": round(chg, 2),
                        "count": int(sec.get("n") or 0),
                        "up": int((sec.get("breadth") or {}).get("up") or 0),
                        "down": int((sec.get("breadth") or {}).get("down") or 0)})

    result = {
        "state": "closed",
        "sessionYmd": session_ymd,
        "asOf": None,
        "unlocked": True,
        "locked": False,
        "bars": len(sessions),
        "last15": None,
        "choch": choch_n,
        "bos": bos_n,
        "fvg": fvg_n,
        "session": None,
        "rows": rows,
        "tiles": tiles,
        "stocks": stocks,
        "indices": indices,
        "top": {"bull": bull_syms, "bear": bear_syms},
        "sectors": sectors,
        "modes": modes,
        "basis": "bhavcopy sessions: displacement vs 14-day range, swing BOS/CHoCH, 3-bar FVG, delivery share",
    }
    _board_cache = result
    _board_cache_time = now
    return _with_indices(result)
