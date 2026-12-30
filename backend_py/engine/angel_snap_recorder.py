"""
Angel One Live SNAP_QUOTE (mode=3) Genuine Bid x Ask Tick & Footprint Recorder.

Connects to wss://smartapisocket.angelone.in/smart-stream during NSE market hours
(Mon-Fri 09:15-15:30 IST), parses binary SNAP_QUOTE packets (LTP, LTQ, day volume,
and 5-level bestBids/bestAsks oriented by price), and classifies each incremental
trade volume using the Lee-Ready / Quote Rule:
  - LTP >= best_ask -> Buy-initiated (ask_vol)
  - LTP <= best_bid -> Sell-initiated (bid_vol)
  - Inside spread   -> Tick-rule tie-break

Persists genuine 1-minute Bid x Ask footprint bars to:
  data/orderflow_live/YYYY-MM-DD/<SYMBOL>.jsonl
"""
from __future__ import annotations

import asyncio
import datetime
import json
import os
import struct
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LIVE_OF_DIR = os.path.join(BASE_DIR, "data", "orderflow_live")
WS_URL = "wss://smartapisocket.angelone.in/smart-stream"

CORE_SYMBOLS = [
    "RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS", "BHARTIARTL", "LT",
    "SBIN", "AXISBANK", "KOTAKBANK", "BAJFINANCE", "HINDUNILVR", "ITC",
    "MARUTI", "SUNPHARMA", "TITAN", "ASIANPAINT", "ULTRACEMCO", "WIPRO",
    "HCLTECH", "NTPC", "POWERGRID", "ONGC", "ADANIENT", "ADANIPORTS",
    "TATASTEEL", "JSWSTEEL", "HINDALCO", "COALINDIA", "TECHM", "DRREDDY",
    "CIPLA", "DIVISLAB", "APOLLOHOSP", "BAJAJFINSV", "M&M", "EICHERMOT",
    "HEROMOTOCO", "TRENT", "BEL", "HAL", "INDUSINDBK", "GRASIM", "DLF",
]


def _ist_now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=5, minutes=30)))


def _is_market_hours() -> bool:
    now = _ist_now()
    if now.weekday() >= 5:
        return False
    mins = now.hour * 60 + now.minute
    return (9 * 60 + 8) <= mins <= (15 * 60 + 31)


def _parse_best5(buf: bytes) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Parse Angel One 200-byte best-5 depth block and orient by price (bids < asks)."""
    if len(buf) < 200:
        return [], []
    g1, g2 = [], []
    for i in range(10):
        off = i * 20
        flag, qty, price_p, orders = struct.unpack_from("<hqqh", buf, off)
        row = {"price": round(price_p / 100.0, 2), "qty": int(qty), "orders": int(orders)}
        if i < 5:
            if row["price"] > 0:
                g1.append(row)
        else:
            if row["price"] > 0:
                g2.append(row)
    if not g1 or not g2:
        return sorted(g1, key=lambda x: x["price"], reverse=True), sorted(g2, key=lambda x: x["price"])
    max1 = max(x["price"] for x in g1)
    min1 = min(x["price"] for x in g1)
    max2 = max(x["price"] for x in g2)
    min2 = min(x["price"] for x in g2)
    if max1 < min2:
        bids, asks = g1, g2
    elif max2 < min1:
        bids, asks = g2, g1
    else:
        bids, asks = g1, g2
    bids.sort(key=lambda x: x["price"], reverse=True)
    asks.sort(key=lambda x: x["price"])
    return bids, asks


class AngelSnapRecorder:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._init()
        return cls._instance

    def _init(self):
        self._lock = threading.Lock()
        self._flush_lock = threading.Lock()
        self.connected = False
        self.subscribed_symbols: List[str] = []
        self.ticks_received = 0
        self.last_tick_at: Optional[str] = None
        self.last_flush_at: Optional[str] = None
        self._last_flush_ts: float = 0.0
        self.last_error: Optional[str] = None
        self._prev_state: Dict[str, Dict[str, Any]] = {}
        self._bars: Dict[str, Dict[int, Dict[str, Any]]] = {}  # sym -> { minute_ts_ms: bar }
        self._bars_10s: Dict[str, Dict[int, Dict[str, Any]]] = {}  # sym -> { 10s_ts_ms: bar }
        self._dynamic_symbols: List[str] = []
        self._ws = None
        self._token_to_sym: Dict[str, str] = {}
        self._live_tokens = set()
        self._running = False
        self._load_today_from_disk()

    def _load_today_from_disk(self) -> None:
        """Reload today's genuine bars after a restart.

        Bars are flushed to `data/orderflow_live/<date>/<SYMBOL>.jsonl` every minute, but they
        were only held in memory before. A restart then served an empty footprint and no live
        delta until the feed rebuilt the day, which reads as "the values disappeared".
        """
        today = _ist_now().strftime("%Y-%m-%d")
        out_dir = os.path.join(LIVE_OF_DIR, today)
        if not os.path.isdir(out_dir):
            return
        try:
            for fn in os.listdir(out_dir):
                if not fn.endswith(".jsonl"):
                    continue
                bars: Dict[int, Dict[str, Any]] = {}
                try:
                    with open(os.path.join(out_dir, fn), encoding="utf-8") as f:
                        for line in f:
                            line = line.strip()
                            if not line:
                                continue
                            try:
                                b = json.loads(line)
                            except Exception:
                                continue
                            ts = int(b.get("timestamp") or 0)
                            if ts:
                                bars[ts] = b
                except Exception:
                    continue
                if bars:
                    self._bars[fn[:-6].upper()] = bars
        except Exception:
            pass

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            total_bars = sum(len(v) for v in self._bars.values())
            return {
                "connected": self.connected,
                "mode": "SNAP_QUOTE",
                "footprintSource": "GENUINE_BID_ASK_SNAP_QUOTE",
                "marketHours": _is_market_hours(),
                "subscribedCount": len(self.subscribed_symbols),
                "ticksReceived": self.ticks_received,
                "genuineBarsRecorded": total_bars,
                "lastFlushAt": self.last_flush_at,
                "lastTickAt": self.last_tick_at,
                "lastError": self.last_error,
            }

    def get_genuine_bars(self, symbol: str) -> Dict[int, Dict[str, Any]]:
        # Deep copy under the lock: the feed thread adds price keys to `levels` while the HTTP
        # thread serialises them, and a shared dict would raise mid-encode.
        clean = symbol.strip().upper()
        with self._lock:
            return {
                ts: {**bar, "levels": {p: dict(lv) for p, lv in (bar.get("levels") or {}).items()}}
                for ts, bar in self._bars.get(clean, {}).items()
            }

    def get_10s_bars(self, symbol: str) -> List[Dict[str, Any]]:
        clean = symbol.strip().upper()
        with self._lock:
            bmap = self._bars_10s.get(clean, {})
            return [dict(bmap[k]) for k in sorted(bmap.keys())]

    def set_dynamic_symbols(self, symbols: List[str]) -> None:
        # Merge, do not replace: the page opens one symbol at a time and each one must stay
        # watched until the session ends.
        clean = [str(s).strip().upper() for s in (symbols or []) if s]
        with self._lock:
            # Keep the whole live board watched: the strategy tracker puts every open call
            # here, and a 60-name cap silently dropped the tail, which is why most rows had
            # no genuine bid/ask footprint at all.
            merged = list(dict.fromkeys(self._dynamic_symbols + clean))
            self._dynamic_symbols = merged[-200:]

    def _process_binary_packet(self, data: bytes, token_to_sym: Dict[str, str]):
        # Angel One SmartStream v2 packet:
        # [0] mode (1=LTP, 2=QUOTE, 3=SNAP_QUOTE), [1] exchType, [2..27] token (25B null-padded)
        if len(data) < 51:
            return
        mode = data[0]
        if mode != 3 or len(data) < 347:
            return
        token = data[2:27].split(b"\x00", 1)[0].decode("ascii", errors="ignore").strip()
        sym = token_to_sym.get(token)
        if not sym:
            return

        # Offsets per SmartStream v2 binary spec:
        # 35: exch_ts (int64 ms), 43: ltp (int32/64 paise), 51: ltq (int64), 67: volume_day (int64), 147..347: best5
        exch_ts = struct.unpack_from("<q", data, 35)[0]
        ltp_raw = struct.unpack_from("<q", data, 43)[0]
        ltq = struct.unpack_from("<q", data, 51)[0]
        vol_day = struct.unpack_from("<q", data, 67)[0]
        ltp = round(ltp_raw / 100.0, 2)
        if ltp <= 0:
            return

        bids, asks = _parse_best5(data[147:347])
        best_bid = bids[0]["price"] if bids else 0.0
        best_ask = asks[0]["price"] if asks else 0.0

        min_ts = (int(exch_ts) // 60000) * 60000 if exch_ts > 0 else (int(time.time() * 1000) // 60000) * 60000
        with self._lock:
            self.ticks_received += 1
            self.last_tick_at = _ist_now().strftime("%Y-%m-%d %H:%M:%S IST")
            prev = self._prev_state.get(sym)
            trade_qty = 0
            if prev is not None and vol_day > prev["vol_day"]:
                trade_qty = int(vol_day - prev["vol_day"])
            elif prev is None and ltq > 0:
                trade_qty = int(ltq)

            if trade_qty > 0:
                # Lee-Ready / Quote classification against genuine Level-1 Bid/Ask
                if best_ask > 0 and ltp >= best_ask:
                    buy_q, sell_q = trade_qty, 0
                elif best_bid > 0 and ltp <= best_bid:
                    buy_q, sell_q = 0, trade_qty
                elif prev is not None and ltp > prev["ltp"]:
                    buy_q, sell_q = trade_qty, 0
                elif prev is not None and ltp < prev["ltp"]:
                    buy_q, sell_q = 0, trade_qty
                else:
                    buy_q = trade_qty // 2
                    sell_q = trade_qty - buy_q

                sym_bars = self._bars.setdefault(sym, {})
                bar = sym_bars.get(min_ts)
                if bar is None:
                    bar = {
                        "timestamp": min_ts,
                        "open": ltp, "high": ltp, "low": ltp, "close": ltp,
                        "volume": 0, "buyVolume": 0, "sellVolume": 0, "delta": 0,
                        "levels": {},  # price_str -> {bidVol, askVol}
                        "genuine": True,
                    }
                    sym_bars[min_ts] = bar
                bar["high"] = max(bar["high"], ltp)
                bar["low"] = min(bar["low"], ltp)
                bar["close"] = ltp
                bar["volume"] += trade_qty
                bar["buyVolume"] += buy_q
                bar["sellVolume"] += sell_q
                bar["delta"] = bar["buyVolume"] - bar["sellVolume"]
                pkey = f"{ltp:.2f}"
                lvl = bar["levels"].setdefault(pkey, {"bidVol": 0, "askVol": 0})
                lvl["askVol"] += buy_q
                lvl["bidVol"] += sell_q

                # Also maintain genuine 10-second Bid x Ask bars for 09:15-09:20 opening scalps
                sec10_ts = ((int(exch_ts) if exch_ts > 0 else min_ts) // 10_000) * 10_000
                sym_10s = self._bars_10s.setdefault(sym, {})
                b10 = sym_10s.get(sec10_ts)
                if b10 is None:
                    b10 = {
                        "timestamp": sec10_ts,
                        "open": ltp, "high": ltp, "low": ltp, "close": ltp,
                        "volume": 0, "buyVolume": 0, "sellVolume": 0, "delta": 0,
                    }
                    sym_10s[sec10_ts] = b10
                b10["high"] = max(b10["high"], ltp)
                b10["low"] = min(b10["low"], ltp)
                b10["close"] = ltp
                b10["volume"] += trade_qty
                b10["buyVolume"] += buy_q
                b10["sellVolume"] += sell_q
                b10["delta"] = b10["buyVolume"] - b10["sellVolume"]

            self._prev_state[sym] = {"ltp": ltp, "vol_day": vol_day}

        # Real-time price push into the shared quote pool. The REST poll loop
        # updates the same pool every 1.5-2 s for chart symbols; this stream
        # carries every trade as it happens, so charts and the tape move on the
        # exchange tick instead of on the next poll.
        try:
            open_p = round(struct.unpack_from("<q", data, 91)[0] / 100.0, 2)
            high_p = round(struct.unpack_from("<q", data, 99)[0] / 100.0, 2)
            low_p = round(struct.unpack_from("<q", data, 107)[0] / 100.0, 2)
            prev_close = round(struct.unpack_from("<q", data, 115)[0] / 100.0, 2)
            chg = round(ltp - prev_close, 2) if prev_close > 0 else 0.0
            pct = round((chg / prev_close) * 100.0, 2) if prev_close > 0 else 0.0
            from backend_py.engine.market_engine import MarketEngine
            MarketEngine.get_instance().update_from_angel_quotes({sym: {
                "symbol": sym, "token": token, "ltp": ltp,
                "open": open_p, "high": high_p, "low": low_p, "close": prev_close,
                "change": chg, "changePercent": pct, "volume": int(vol_day),
                "exchange": "NSE", "source": "angelone", "broker": "angelone",
            }})
        except Exception:
            pass

    async def run_forever(self):
        if self._running:
            return
        self._running = True
        import websockets
        from backend_py.engine.angel_engine import angel_engine

        while True:
            try:
                if not _is_market_hours():
                    self.connected = False
                    await asyncio.sleep(30)
                    continue
                if not angel_engine or not angel_engine.is_connected():
                    self.connected = False
                    self.last_error = "Angel One not connected"
                    await asyncio.sleep(15)
                    continue

                sess = angel_engine.session or {}
                jwt_tok = sess.get("jwtToken") or ""
                feed_tok = sess.get("feedToken") or ""
                if not jwt_tok or not feed_tok:
                    self.last_error = "Missing jwtToken/feedToken"
                    await asyncio.sleep(15)
                    continue

                tokens = []
                token_to_sym: Dict[str, str] = {}
                syms = []
                with self._lock:
                    target_syms = list(dict.fromkeys(CORE_SYMBOLS + self._dynamic_symbols))
                for s in target_syms:
                    tok = angel_engine.symbol_to_token.get(s)
                    if tok:
                        tokens.append(str(tok))
                        token_to_sym[str(tok)] = s
                        syms.append(s)

                if not tokens:
                    await asyncio.sleep(30)
                    continue

                headers = {
                    "Authorization": jwt_tok,
                    "x-api-key": angel_engine.api_key,
                    "x-client-code": angel_engine.client_code,
                    "x-feed-token": feed_tok,
                }
                async with websockets.connect(WS_URL, additional_headers=headers, ping_interval=20, ping_timeout=20) as ws:
                    self.connected = True
                    self.last_error = None
                    self.subscribed_symbols = syms
                    # Angel allows at most 50 tokens per subscribe frame; one big
                    # frame can be cut off silently by the server.
                    for _i in range(0, len(tokens), 50):
                        sub_msg = {
                            "correlationID": f"gb_snap_{_i // 50}",
                            "action": 1,
                            "params": {
                                "mode": 3,  # SNAP_QUOTE (5-level Bid/Ask + LTQ + Vol)
                                "tokenList": [{"exchangeType": 1, "tokens": tokens[_i:_i + 50]}],
                            },
                        }
                        await ws.send(json.dumps(sub_msg))
                    with self._lock:
                        self._live_tokens = set(tokens)
                    # A chart can ask for any symbol while the socket is open; the watcher adds
                    # its token without dropping the stream.
                    watcher = asyncio.create_task(self._watch_new_symbols(ws, token_to_sym))
                    try:
                        async for msg in ws:
                            if isinstance(msg, (bytes, bytearray)):
                                try:
                                    self._process_binary_packet(bytes(msg), token_to_sym)
                                except Exception:
                                    pass          # one bad packet must not drop the feed
                            if not _is_market_hours():
                                self.flush_today()
                                break
                            if time.time() - self._last_flush_ts >= 30:
                                self.flush_today()
                    finally:
                        watcher.cancel()
                        # Keep today's tape on disk even if the socket drops before a timer tick.
                        self.flush_today()
            except Exception as e:
                self.connected = False
                self.last_error = str(e)
                await asyncio.sleep(10)

    async def _watch_new_symbols(self, ws, token_to_sym: Dict[str, str]):
        """Subscribe tokens for symbols the page asks for after the socket is open."""
        from backend_py.engine.angel_engine import angel_engine
        while True:
            await asyncio.sleep(5)
            try:
                # Persist the day's bars from this loop too: it keeps running across socket
                # reconnects, so a dropped feed can no longer stop the disk flush all day.
                if time.time() - self._last_flush_ts >= 30:
                    self.flush_today()
                with self._lock:
                    target = list(dict.fromkeys(CORE_SYMBOLS + self._dynamic_symbols))
                    live = set(self._live_tokens)
                new: List[str] = []
                for s in target:
                    tok = str(angel_engine.symbol_to_token.get(s) or "") if angel_engine else ""
                    if tok and tok not in live:
                        token_to_sym[tok] = s
                        live.add(tok)
                        new.append(tok)
                if not new:
                    continue
                for _i in range(0, len(new), 50):
                    await ws.send(json.dumps({
                        "correlationID": f"gb_add_{_i // 50}",
                        "action": 1,
                        "params": {"mode": 3, "tokenList": [{"exchangeType": 1, "tokens": new[_i:_i + 50]}]},
                    }))
                with self._lock:
                    self._live_tokens = live
                    known = set(self.subscribed_symbols)
                    known.update(token_to_sym[t] for t in new)
                    self.subscribed_symbols = sorted(known)
            except Exception:
                return

    def flush_today(self):
        """Write each symbol's bars. One bad file must not stop the rest of the day.

        The flush used to abort on the first write error, and the files then stayed frozen at
        whatever minute it stopped (measured 2026-12-14: disk held 4 bars per symbol from 09:19
        while memory held 3,700 live bars). The page reads memory, so it looked fine, but a
        restart would have reloaded a 09:19 session. Each write is now isolated and the file
        is replaced in one step, so a partial write cannot truncate good data. A non-blocking
        lock keeps the packet loop and the watcher loop from writing at the same time.
        """
        if not self._flush_lock.acquire(blocking=False):
            return 0
        try:
            today = _ist_now().strftime("%Y-%m-%d")
            out_dir = os.path.join(LIVE_OF_DIR, today)
            try:
                os.makedirs(out_dir, exist_ok=True)
            except Exception as exc:
                self.last_error = f"flush dir: {exc}"
                return 0
            written = 0
            with self._lock:
                # Deep copy under the lock: the feed thread adds price keys while we serialise.
                items = [
                    (s, {ts: {**b, "levels": {p: dict(lv) for p, lv in (b.get("levels") or {}).items()}}
                           for ts, b in m.items()})
                    for s, m in self._bars.items() if m
                ]
            for sym, bars_map in items:
                out_p = os.path.join(out_dir, f"{sym}.jsonl")
                tmp_p = out_p + ".tmp"
                try:
                    with open(tmp_p, "w", encoding="utf-8") as f:
                        for ts in sorted(bars_map.keys()):
                            f.write(json.dumps(bars_map[ts]) + "\n")
                    os.replace(tmp_p, out_p)
                    written += 1
                except Exception as exc:
                    self.last_error = f"flush {sym}: {exc}"
                    try:
                        if os.path.exists(tmp_p):
                            os.remove(tmp_p)
                    except Exception:
                        pass
            self.last_flush_at = _ist_now().strftime("%Y-%m-%d %H:%M:%S IST")
            self._last_flush_ts = time.time()
            return written
        finally:
            self._flush_lock.release()


angel_snap_recorder = AngelSnapRecorder()
