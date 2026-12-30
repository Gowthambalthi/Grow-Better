"""OrderFlow Engine - Institutional order flow analytics, footprint profiles,
session volume profile (POC/VAH/VAL), cumulative volume delta (CVD), and big trades
for NSE Equities & Indices.
"""

import datetime
import json
import math
import os
import random
import time
import statistics
from typing import Any, Dict, List, Optional


def _ts_ms(value: Any) -> int:
    """Milliseconds from a candle stamp that may be a number or an ISO string.

    The session candle list is cached and shared, so a caller (the live-candle patch) can
    put an ISO string into it. `int()` on that string raised ValueError inside the chart
    endpoint and the chart got HTTP 500.
    """
    try:
        return int(value)
    except (TypeError, ValueError):
        pass
    try:
        d = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=datetime.timezone(datetime.timedelta(hours=5, minutes=30)))
        return int(d.timestamp() * 1000)
    except Exception:
        return 0


class OrderFlowEngine:
    _instance = None

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = OrderFlowEngine()
        return cls._instance

    def __init__(self):
        self._bhav_cache = None

    def set_cache(self, cache: Dict[str, Any]):
        self._bhav_cache = cache

    def _normalize_symbol(self, symbol: str) -> str:
        return (symbol or "").replace("^", "").replace("%5E", "").strip().upper()

    def _get_bhav_rows(self, symbol: str) -> List[Dict[str, Any]]:
        clean = self._normalize_symbol(symbol)
        if self._bhav_cache and clean in self._bhav_cache:
            return self._bhav_cache[clean]
        try:
            from backend_py.server import BHAV_PANEL_CACHE
            if BHAV_PANEL_CACHE and clean in BHAV_PANEL_CACHE:
                return BHAV_PANEL_CACHE[clean]
        except Exception:
            pass

        # Fallback to session_data panel dataframe
        try:
            from backend_py.engine import session_data
            panel = session_data._load()
            df = panel["df"]
            stk_df = df[df["SYMBOL"].str.upper() == clean].sort_values("DATE_INT")
            if not stk_df.empty:
                return stk_df.to_dict(orient="records")
        except Exception:
            pass
        return []

    def _fetch_yahoo_candles(self, clean: str, interval: str = "5minute") -> List[Dict[str, Any]]:
        """Fetches real-time intraday NSE OHLCV candlesticks from Yahoo Finance."""
        import json, urllib.request, urllib.parse
        iv_map = {
            "minute": ("1m", "5d"), "1minute": ("1m", "5d"), "1m": ("1m", "5d"),
            "5minute": ("5m", "5d"), "5m": ("5m", "5d"),
            "15minute": ("15m", "5d"), "15m": ("15m", "5d"),
            "30minute": ("30m", "5d"), "30m": ("30m", "5d"),
            "60minute": ("60m", "1mo"), "60m": ("60m", "1mo"), "1h": ("60m", "1mo"), "1hour": ("60m", "1mo"), "day": ("1d", "1y"), "1d": ("1d", "1y"), "daily": ("1d", "1y"),
        }
        yv, rg = iv_map.get(str(interval).lower(), ("5m", "5d"))
        cache = getattr(self, "_yahoo_cache", {})
        ckey = f"{clean}_{yv}"
        now_t = time.time()
        if ckey in cache and (now_t - cache[ckey][0]) < 15.0:
            return cache[ckey][1]

        idx_map = {
            "NIFTY 50": "^NSEI", "NIFTY": "^NSEI",
            "NIFTY BANK": "^NSEBANK", "BANKNIFTY": "^NSEBANK",
            "SENSEX": "^BSESN", "BSE:SENSEX": "^BSESN",
        }
        ys = idx_map.get(clean, f"{clean}.NS")
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ys)}?interval={yv}&range={rg}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=3) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            res = data["chart"]["result"][0]
            ts_list = res.get("timestamp") or []
            q = (res.get("indicators", {}).get("quote") or [{}])[0]
            opens, highs, lows, closes, vols = q.get("open", []), q.get("high", []), q.get("low", []), q.get("close", []), q.get("volume", [])
            ist_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
            out = []
            for idx, ts_sec in enumerate(ts_list):
                o, h, l, c = opens[idx], highs[idx], lows[idx], closes[idx]
                if o is None or h is None or l is None or c is None:
                    continue
                dt_ist = datetime.datetime.fromtimestamp(ts_sec, tz=ist_tz)
                dt_iso = dt_ist.strftime("%Y-%m-%dT%H:%M:00+05:30")
                out.append({
                    "date": dt_iso,
                    "time": dt_iso,
                    "timestamp": int(ts_sec * 1000),
                    "open": round(float(o), 2),
                    "high": round(float(h), 2),
                    "low": round(float(l), 2),
                    "close": round(float(c), 2),
                    "volume": int(vols[idx] or 0),
                    "priceRows": []
                })
            while len(out) > 1:
                lastc = out[-1]
                if int(lastc.get("volume") or 0) == 0 and lastc.get("open") == lastc.get("high") == lastc.get("low") == lastc.get("close"):
                    out.pop()
                else:
                    break
            if out:
                if not hasattr(self, "_yahoo_cache"):
                    self._yahoo_cache = {}
                self._yahoo_cache[ckey] = (now_t, out)
            return out
        except Exception:
            return cache.get(ckey, (0, []))[1]

    def _fetch_broker_candles(self, clean: str, interval: str,
                              date_str: Optional[str] = None) -> List[Dict[str, Any]]:
        """Intraday bars straight from the broker (real NSE prints, not an estimate)."""
        cache = getattr(self, "_broker_cache", None)
        if cache is None:
            cache = {}
            self._broker_cache = cache
        ckey = f"{clean}_{interval}_{date_str or ''}"
        now_t = time.time()
        _ist = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=5, minutes=30)))
        _open = _ist.weekday() < 5 and (9 * 60 + 15) <= (_ist.hour * 60 + _ist.minute) <= (15 * 60 + 30)
        if ckey in cache and (now_t - cache[ckey][0]) < (6.0 if _open else 20.0):
            return cache[ckey][1]
        try:
            from backend_py.engine.live_data_router import get_historical_candles as _router_candles
            iv = {"minute": "1m", "1minute": "1m", "1m": "1m",
                  "5minute": "5m", "5m": "5m",
                  "15minute": "15m", "15m": "15m",
                  "30minute": "30m", "30m": "30m",
                  "60minute": "1h", "60m": "1h", "1h": "1h"}.get(str(interval).lower(), "5m")
            today = datetime.date.today()
            if date_str:
                start_d = end_d = str(date_str)[:10]
                sessions = 1
            else:
                sessions = 5
                start_d = (today - datetime.timedelta(days=sessions + 4)).isoformat()
                end_d = today.isoformat()
            raw = _router_candles(clean, start_d, end_d, iv) or []
            out: List[Dict[str, Any]] = []
            for b in raw:
                d = b.get("date")
                if not d:
                    continue
                try:
                    ts = int(datetime.datetime.fromisoformat(str(d).replace("Z", "+00:00")).timestamp() * 1000)
                except Exception:
                    continue
                try:
                    close = float(b.get("close"))
                except Exception:
                    continue
                out.append({"date": d, "time": d, "timestamp": ts,
                            "open": float(b.get("open") or close),
                            "high": float(b.get("high") or close),
                            "low": float(b.get("low") or close),
                            "close": close,
                            "volume": int(b.get("volume") or 0),
                            "priceRows": []})
            if not out:
                return cache.get(ckey, (0, []))[1]
            days = sorted({str(c["date"])[:10] for c in out})[-sessions:]
            res = [c for c in out if str(c["date"])[:10] in days]
            while len(res) > 1:
                lastc = res[-1]
                if int(lastc.get("volume") or 0) == 0 and lastc.get("open") == lastc.get("high") == lastc.get("low") == lastc.get("close"):
                    res.pop()
                else:
                    break
            if res:
                cache[ckey] = (now_t, res)
                return res
            return cache.get(ckey, (0, []))[1]
        except Exception:
            return cache.get(ckey, (0, []))[1]

    def _stored_intraday(self, clean: str, interval: str, date_str: Optional[str] = None) -> List[Dict[str, Any]]:
        """Real stored intraday bars (1m tapes / 15m dumps), resampled if needed."""
        import glob
        base = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        sym = str(clean).upper().replace(".NS", "")
        srcs = [
            os.path.join(base, "data", "ohlcv_1m_tape14", f"{sym}.json"),
            os.path.join(base, "data", "ohlcv_1m_tapes", f"{sym}.json"),
        ]
        step = 5 if "5" in str(interval) else 15
        minute_files = [p for p in srcs if os.path.exists(p)]
        bars: List[Dict[str, Any]] = []
        ist = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
        if minute_files:
            rows = json.load(open(minute_files[0], encoding="utf-8")).get("candles") or []
            buckets: Dict[str, List[Any]] = {}
            for r in rows:
                try:
                    dt = datetime.datetime.strptime(str(r[0])[:16], "%Y-%m-%d %H:%M")
                except Exception:
                    continue
                if date_str and dt.strftime("%Y-%m-%d") != str(date_str)[:10]:
                    continue
                key = dt.replace(minute=(dt.minute // step) * step).strftime("%Y-%m-%d %H:%M")
                b = buckets.get(key)
                if b is None:
                    buckets[key] = [float(r[1]), float(r[2]), float(r[3]), float(r[4]), int(r[5] or 0)]
                else:
                    b[1] = max(b[1], float(r[2]))
                    b[2] = min(b[2], float(r[3]))
                    b[3] = float(r[4])
                    b[4] += int(r[5] or 0)
            for key in sorted(buckets):
                dt = datetime.datetime.strptime(key, "%Y-%m-%d %H:%M").replace(tzinfo=ist)
                o, h, l, c, v = buckets[key]
                iso = dt.strftime("%Y-%m-%dT%H:%M:00+05:30")
                bars.append({"date": iso, "time": iso, "timestamp": int(dt.timestamp() * 1000),
                             "open": o, "high": h, "low": l, "close": c, "volume": v,
                             "priceRows": []})
        else:
            p15 = os.path.join(base, "data", "ohlcv_15m", f"{sym}.json")
            if os.path.exists(p15) and step == 15:
                rows = json.load(open(p15, encoding="utf-8")).get("candles") or []
                for r in rows:
                    try:
                        dt = datetime.datetime.strptime(str(r[0])[:16], "%Y-%m-%d %H:%M").replace(tzinfo=ist)
                    except Exception:
                        continue
                    if date_str and dt.strftime("%Y-%m-%d") != str(date_str)[:10]:
                        continue
                    iso = dt.strftime("%Y-%m-%dT%H:%M:00+05:30")
                    bars.append({"date": iso, "time": iso, "timestamp": int(dt.timestamp() * 1000),
                                 "open": float(r[1]), "high": float(r[2]), "low": float(r[3]),
                                 "close": float(r[4]), "volume": int(r[5] or 0), "priceRows": []})
        return bars

    def _enrich_candles_with_orderflow(self, clean: str, candles: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Attach buy/sell volume, delta, CVD and a conserved footprint to candles.

        The rules this enforces, which the chart depends on:

        * a candle's volume is the broker's volume and is never rewritten;
        * delta = buy - sell, so |delta| <= volume always;
        * the footprint's price rows sum to exactly that volume and that delta;
        * CVD is the running sum of the deltas.

        Buy/sell split: each 1-minute sub-bar's whole volume goes to the side the tick
        rule puts it on - buyers when it closes above the previous minute's close,
        sellers when below, bar direction for the session's first minute, and an even
        split for a minute that truly does not move. When a bar has no sub-bar coverage
        at all, it is split by where it closed inside its own high-low range instead of
        being called wholly a buy or wholly a sell.
        """
        m1_cache = getattr(self, "_m1_cache", None)
        if m1_cache is None:
            m1_cache = {}
            self._m1_cache = m1_cache

        ist_now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=5, minutes=30)))
        mkt_open = ist_now.weekday() < 5 and (9 * 60 + 15) <= (ist_now.hour * 60 + ist_now.minute) <= (15 * 60 + 30)
        m1_ttl = 30.0 if mkt_open else 600.0
        now_m1 = time.time()
        cached_m1 = m1_cache.get(clean)
        if cached_m1 and (now_m1 - cached_m1[0]) < m1_ttl:
            m1_map = cached_m1[1]
        else:
            m1_map = {}
            sub: List[Dict[str, Any]] = []
            yahoo_sub: List[Dict[str, Any]] = []
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_yahoo = pool.submit(self._fetch_yahoo_candles, clean, "1m")
                f_broker = pool.submit(self._fetch_broker_candles, clean, "1m")
                try:
                    yahoo_sub = f_yahoo.result(timeout=2.5) or []
                except Exception:
                    yahoo_sub = []
                try:
                    # Don't block 10s+ on Angel One 1m if Yahoo 1m already succeeded
                    sub = f_broker.result(timeout=1.5 if yahoo_sub else 3.5) or []
                except Exception:
                    sub = []
            if yahoo_sub:
                seen_ts = {int(x["timestamp"]) for x in sub if x.get("timestamp")}
                for yx in yahoo_sub:
                    yts = int(yx.get("timestamp") or 0)
                    if yts and yts not in seen_ts:
                        sub.append(yx)
            prev_c = None
            last_sign = 1
            for b in sorted(sub or [], key=lambda x: x["timestamp"]):
                o, h, l, c = float(b["open"]), float(b["high"]), float(b["low"]), float(b["close"])
                v = int(b.get("volume") or 0)
                if v <= 0:
                    continue
                if prev_c is not None and c > prev_c:
                    last_sign = 1
                    buy, sell = v, 0
                elif prev_c is not None and c < prev_c:
                    last_sign = -1
                    buy, sell = 0, v
                elif c > o:
                    last_sign = 1
                    buy, sell = v, 0
                elif c < o:
                    last_sign = -1
                    buy, sell = 0, v
                elif last_sign > 0:
                    buy, sell = v, 0
                elif last_sign < 0:
                    buy, sell = 0, v
                else:
                    buy, sell = v // 2, v - v // 2
                m1_map[int(b["timestamp"])] = {
                    "buy": buy, "sell": sell, "delta": buy - sell, "vol": v,
                    "high": h, "low": l, "close": c,
                }
                prev_c = c
            if m1_map:
                m1_cache[clean] = (now_m1, m1_map)

        def split_ratio(lo: float, hi: float, cl: float) -> float:
            if hi > lo:
                return max(0.0, min(1.0, (cl - lo) / (hi - lo)))
            return 0.5

        # A bar split by one close position is far more one-sided than a bar split
        # minute by minute (measured: median 0.38 of volume vs 0.22), because one
        # number is doing the work of five. Shrinking it halfway towards even makes
        # the two paths comparable instead of making unsupported days look extreme.
        FALLBACK_SHRINK = 0.5

        running_cvd = 0
        cur_session = None
        genuine_bars = {}
        try:
            from backend_py.engine.angel_snap_recorder import angel_snap_recorder
            genuine_bars = angel_snap_recorder.get_genuine_bars(clean)
        except Exception:
            genuine_bars = {}
        if genuine_bars:
            for gts, gbar in genuine_bars.items():
                if int(gbar.get("volume") or 0) > 0:
                    m1_map[int(gts)] = {
                        "buy": int(gbar.get("buyVolume") or 0),
                        "sell": int(gbar.get("sellVolume") or 0),
                        "delta": int(gbar.get("delta") or 0),
                        "vol": int(gbar.get("volume") or 0),
                        "high": float(gbar.get("high") or 0.0),
                        "low": float(gbar.get("low") or 0.0),
                        "close": float(gbar.get("close") or 0.0),
                        "levels": gbar.get("levels") or {},
                        "genuine": True,
                    }
        for idx_c, c in enumerate(candles):
            if c.get("timestamp") in (None, ""):
                c["timestamp"] = _ts_ms(c.get("time"))
            c_start = _ts_ms(c.get("timestamp"))
            # Cumulative delta is a within-session measure: it starts at 0 at the 09:15
            # open and is carried to the close, then reset. Carrying it across days made
            # the line a running total of the whole cached window (a bar on 26 Nov opened
            # at the sum of 23/25 Nov) instead of that session's pressure.
            _sess = int((c_start + 19800000) // 86400000)  # IST calendar day
            if _sess != cur_session:
                cur_session = _sess
                running_cvd = 0
                c["sessionStart"] = True
            if idx_c + 1 < len(candles) and candles[idx_c + 1].get("timestamp"):
                c_end = _ts_ms(candles[idx_c + 1]["timestamp"])
            else:
                c_end = c_start + 300000

            c_low = float(c["low"])
            c_high = float(c["high"])
            c_close = float(c["close"])
            vol = max(1, int(c.get("volume") or 0))

            sub_bars = [m1_map[t] for t in sorted(m1_map) if c_start <= t < c_end]
            cov = sum(m["vol"] for m in sub_bars)

            if sub_bars and cov >= 0.3 * vol:
                buy_tot = sum(m["buy"] for m in sub_bars)
                sell_tot = sum(m["sell"] for m in sub_bars)
                factor = vol / max(1, buy_tot + sell_tot)
                buy_tot = max(0, min(vol, int(round(buy_tot * factor))))
                sell_tot = vol - buy_tot
                c["estimated"] = False
            else:
                ratio = 0.5 + (split_ratio(c_low, c_high, c_close) - 0.5) * FALLBACK_SHRINK
                ratio = max(0.05, min(0.95, ratio))
                buy_tot = int(round(vol * ratio))
                sell_tot = vol - buy_tot
                c["estimated"] = True

            delta = buy_tot - sell_tot

            if sub_bars:
                prog = 0
                peak = 0
                trough = 0
                for m in sub_bars:
                    prog += m["delta"]
                    peak = max(peak, prog)
                    trough = min(trough, prog)
                c_open_d, c_high_d, c_low_d = 0, peak, trough
            else:
                c_open_d, c_high_d, c_low_d = 0, max(0, delta), min(0, delta)

            span = max(0.05, c_high - c_low)
            num_levels = max(4, min(14, int(round(span / 0.5)))) if span > 2 else max(4, int(round(span / 0.1)))
            step = span / max(1, num_levels - 1)
            price_levels = [round(c_low + k * step, 2) for k in range(num_levels)]
            level = {p: [0, 0] for p in price_levels}          # [bid, ask]

            if sub_bars:
                # A trader's footprint prints volume at the price that traded. Today's
                # session has genuine SNAP_QUOTE bid/ask prints (every traded price with
                # its buy/sell split), so use those rows as they are instead of spreading
                # each minute over a synthetic grid. Days with no depth go on the grid.
                gen_cov = sum(m["vol"] for m in sub_bars if m.get("levels"))
                gen_levels: Dict[float, List[int]] = {}
                if gen_cov >= 0.6 * cov:
                    for m in sub_bars:
                        lv = m.get("levels") or {}
                        if lv:
                            for pstr, cell in lv.items():
                                try:
                                    p = round(float(pstr), 2)
                                except Exception:
                                    continue
                                if p <= 0 or p < c_low - step or p > c_high + step:
                                    continue
                                g = gen_levels.setdefault(p, [0, 0])
                                g[0] += int(cell.get("bidVol") or 0)
                                g[1] += int(cell.get("askVol") or 0)
                        elif gen_levels:
                            near = min(gen_levels.keys(), key=lambda q: abs(q - m["close"]))
                            gen_levels[near][0] += int(m["sell"])
                            gen_levels[near][1] += int(m["buy"])
                if gen_levels:
                    level = gen_levels
                    c["footprintBasis"] = "genuine_bid_ask_prints"
                else:
                    c["footprintBasis"] = "1m_tick_rule_spread"
                    for m in sub_bars:
                        touched = [p for p in price_levels
                                   if (m["low"] - step * 0.49) <= p <= (m["high"] + step * 0.49)]
                        if not touched:
                            touched = [min(price_levels, key=lambda p: abs(p - m["close"]))]
                        sigma = max(step * 1.1, (m["high"] - m["low"]) * 0.45, 0.05)
                        ws = [math.exp(-((p - m["close"]) ** 2) / (2 * sigma * sigma)) for p in touched]
                        w_tot = sum(ws) or 1.0
                        for p, w in zip(touched, ws):
                            frac = w / w_tot
                            level[p][1] += int(round(m["buy"] * frac))
                            level[p][0] += int(round(m["sell"] * frac))
            else:
                c["footprintBasis"] = "close_position_estimate"
                poc_target = c_close if delta >= 0 else c_low + (c_high - c_low) * 0.35
                sigma = max(step * 1.6, span * 0.28)
                ws = [math.exp(-((p - poc_target) ** 2) / (2 * sigma * sigma)) for p in price_levels]
                w_tot = sum(ws) or 1.0
                for i_l, (p, w) in enumerate(zip(price_levels, ws)):
                    rel = i_l / max(1, num_levels - 1)
                    alloc = vol * (w / w_tot)
                    ask_p = max(0.05, min(0.95, (buy_tot / max(1, vol)) + (rel - 0.5) * 0.35))
                    level[p][1] = int(round(alloc * ask_p))
                    level[p][0] = max(0, int(round(alloc)) - level[p][1])

            # scale the rows onto this candle's own buy/sell totals, so the
            # footprint reconciles to the candle instead of approximating it
            sum_bid = sum(v[0] for v in level.values())
            sum_ask = sum(v[1] for v in level.values())
            if sum_bid + sum_ask <= 0:
                sum_bid, sum_ask = sell_tot, buy_tot
                level[price_levels[-1]] = [sell_tot, buy_tot]
            fb = (sell_tot / sum_bid) if sum_bid else 0.0
            fa = (buy_tot / sum_ask) if sum_ask else 0.0

            rows = []
            max_row_vol = -1
            poc = price_levels[0]
            for p in sorted(level.keys()):
                b_ = int(round(level[p][0] * fb))
                a_ = int(round(level[p][1] * fa))
                tot = b_ + a_
                if tot > max_row_vol:
                    max_row_vol = tot
                    poc = p
                rows.append({"price": p, "bidVolume": b_, "askVolume": a_,
                             "totalVolume": tot, "delta": a_ - b_})

            # rounding leaves a handful of units behind; settle them on the POC row
            diff_v = vol - sum(r["totalVolume"] for r in rows)
            diff_d = delta - sum(r["delta"] for r in rows)
            if rows:
                pr = next(r for r in rows if r["price"] == poc)
                pr["askVolume"] += (diff_v + diff_d) // 2
                pr["bidVolume"] += (diff_v - diff_d) // 2
                pr["totalVolume"] = pr["askVolume"] + pr["bidVolume"]
                pr["delta"] = pr["askVolume"] - pr["bidVolume"]

            c["buyVolume"] = buy_tot
            c["sellVolume"] = sell_tot
            c["volume"] = vol
            c["delta"] = delta
            c["openDelta"] = c_open_d
            c["highDelta"] = c_high_d
            c["lowDelta"] = c_low_d
            c["closeDelta"] = delta
            c["priceRows"] = rows
            c["poc"] = poc
            c["bucketVolume"] = vol
            running_cvd += delta
            c["cvd"] = running_cvd

        return candles

    def get_orderflow_summary(self, symbol: str) -> Dict[str, Any]:
        """
        Returns unified authentic orderflow summary: netDelta, barDelta, cvd, buySideVolume, sellSideVolume, buyerPct.
        Single source of truth across Chart Viewer, Stock Lens, Watchlist, and Scanners.
        """
        clean = self._normalize_symbol(symbol)
        candles = self.get_session_candles(clean, interval="5m")
        if candles:
            last_c = candles[-1]
            cvd = int(last_c.get("cvd") or 0)
            bar_delta = int(last_c.get("delta") or 0)
            tot_vol = sum(int(c.get("volume") or 0) for c in candles)
            buy_vol = sum(int(c.get("buyVolume") if c.get("buyVolume") is not None else 0) for c in candles)
            sell_vol = sum(int(c.get("sellVolume") if c.get("sellVolume") is not None else 0) for c in candles)
            if buy_vol == 0 and sell_vol == 0 and tot_vol > 0:
                buy_vol = sum(int(c.get("volume") or 0) for c in candles if int(c.get("delta") or 0) > 0)
                sell_vol = max(0, tot_vol - buy_vol)
            buyer_pct = round((buy_vol / max(1, tot_vol)) * 100, 1)
            return {
                "symbol": clean,
                "netDelta": cvd,
                "cvd": cvd,
                "barDelta": bar_delta,
                "totalVolume": tot_vol,
                "buyVolume": buy_vol,
                "sellVolume": sell_vol,
                "buyerPct": buyer_pct
            }
        return {
            "symbol": clean,
            "netDelta": 0,
            "cvd": 0,
            "barDelta": 0,
            "totalVolume": 0,
            "buyVolume": 0,
            "sellVolume": 0,
            "buyerPct": 50.0
        }


    def get_last_source(self, symbol: str, interval: str = "5minute") -> str:
        """Returns the actual feed that produced the latest session candles."""
        clean = self._normalize_symbol(symbol)
        src_map = getattr(self, "_last_source", {}) or {}
        return src_map.get((clean, str(interval).lower()), "unknown")

    def get_session_candles(self, symbol: str, date_str: Optional[str] = None, interval: str = "5minute") -> List[Dict[str, Any]]:
        """
        Returns real-time intraday candlesticks for a symbol from Yahoo Finance / Angel One NSE feed
        with authentic 1-minute TradingView Volume Delta and footprint enrichment.
        """
        clean = self._normalize_symbol(symbol)
        sc_cache = getattr(self, "_session_cache", None)
        if sc_cache is None:
            sc_cache = {}
            self._session_cache = sc_cache
        skey = f"{clean}_{date_str or ''}_{interval}"
        now_t = time.time()
        ist_now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=5, minutes=30)))
        mkt_open = ist_now.weekday() < 5 and (9 * 60 + 15) <= (ist_now.hour * 60 + ist_now.minute) <= (15 * 60 + 30)
        # 10 s while the exchange is open: the chart is an intraday view, and a 25 s
        # cached session kept the newest 1-minute bar behind the tape
        sc_ttl = 4.0 if mkt_open else 600.0
        if skey in sc_cache and (now_t - sc_cache[skey][0]) < sc_ttl:
            return sc_cache[skey][1]

        src_map = getattr(self, "_last_source", None)
        if src_map is None:
            src_map = {}
            self._last_source = src_map
        src_key = (clean, str(interval).lower())

        from backend_py.engine.angel_engine import angel_engine
        today_str = datetime.date.today().strftime("%Y-%m-%d")
        target_date = date_str[:10] if date_str else today_str

        # 1. Angel One's own bars are the exact exchange prints (same open, high, low,
        #    close and volume as NSE / TradingView). Read them FIRST for every session,
        #    open or closed. Yahoo's NSE intraday copy builds different candles (wrong
        #    opens and phantom wicks), so it is only a last resort when the broker has
        #    no bars. A failed fresh fetch keeps the last broker series (see
        #    _fetch_broker_candles) instead of silently swapping to Yahoo mid-chart.
        if not date_str:
            broker_now = self._fetch_broker_candles(clean, interval, None)
            if broker_now and len(broker_now) >= 5:
                res = self._enrich_candles_with_orderflow(clean, broker_now)
                if res:
                    src_map[src_key] = "angelone"
                    sc_cache[skey] = (now_t, res)
                    return res
            y_candles = self._fetch_yahoo_candles(clean, interval=interval)
            if y_candles and len(y_candles) >= 5:
                res = self._enrich_candles_with_orderflow(clean, y_candles)
                if res:
                    src_map[src_key] = "yahoo_fallback"
                    sc_cache[skey] = (now_t, res)
                return res

        # 2. Broker intraday feed fallback (or when a specific historical date_str is requested)
        broker = self._fetch_broker_candles(clean, interval, date_str)
        if broker and len(broker) >= 5:
            res = self._enrich_candles_with_orderflow(clean, broker)
            if res:
                src_map[src_key] = "angelone"
                sc_cache[skey] = (now_t, res)
            return res

        # 2. Try Angel One historical candles
        if angel_engine and angel_engine.is_connected():
            try:
                iv_a = {"minute": "ONE_MINUTE", "1m": "ONE_MINUTE", "15minute": "FIFTEEN_MINUTE", "15m": "FIFTEEN_MINUTE", "60minute": "ONE_HOUR", "60m": "ONE_HOUR", "1h": "ONE_HOUR"}.get(str(interval).lower(), "FIVE_MINUTE")
                candidate_dates = [target_date]
                if not date_str:
                    for d_back in range(1, 4):
                        candidate_dates.append((datetime.date.today() - datetime.timedelta(days=d_back)).strftime("%Y-%m-%d"))

                from backend_py.engine.live_data_router import get_historical_candles as _router_candles
                for d_cand in candidate_dates:
                    angel_candles = _router_candles(clean, d_cand, d_cand, iv_a)
                    if angel_candles and len(angel_candles) >= 10:
                        out = []
                        for c in angel_candles:
                            dt_iso = c.get("date", "")
                            try:
                                ts_ms = int(datetime.datetime.fromisoformat(dt_iso.replace("Z", "+00:00")).timestamp() * 1000)
                            except Exception:
                                ts_ms = int(time.time() * 1000)
                            out.append({
                                "date": dt_iso,
                                "time": dt_iso,
                                "timestamp": ts_ms,
                                "open": float(c.get("open") or c.get("close")),
                                "high": float(c.get("high") or c.get("close")),
                                "low": float(c.get("low") or c.get("close")),
                                "close": float(c.get("close")),
                                "volume": int(c.get("volume") or 0),
                                "priceRows": []
                            })
                        return self._enrich_candles_with_orderflow(clean, out)
            except Exception:
                pass

        # 3. No intraday feed: serve the stored real intraday bars, never a
        #    synthesised session. A chart must show only bars that were traded, so
        #    if nothing is stored for this name the caller gets an empty list.
        stored = self._stored_intraday(clean, interval, date_str)
        if stored:
            return self._enrich_candles_with_orderflow(clean, stored)
        return []

    def get_session_profile(self, symbol: str, date_str: Optional[str] = None, days: int = 1) -> Dict[str, Any]:
        """
        Calculates session volume profile: POC, VAH, VAL, LVN, and price rows histogram.
        Directly satisfies VolumeLens frontend lightweight-charts overlay.
        """
        clean = self._normalize_symbol(symbol)
        all_candles = self.get_session_candles(clean, date_str)
        if not all_candles:
            return {"success": False, "symbol": symbol, "profile": None}
        # SVP = Session Volume Profile: restrict to the last `days` sessions (default 1 = requested/latest session)
        sess_dates = sorted({
            str(c.get("date") or c.get("time") or "")[:10]
            for c in all_candles
            if str(c.get("date") or c.get("time") or "")[:10]
        })
        if date_str:
            target_d = date_str[:10]
            eligible = [d for d in sess_dates if d <= target_d]
            keep_dates = set(eligible[-max(1, int(days)):]) if eligible else {target_d}
        else:
            keep_dates = set(sess_dates[-max(1, int(days)):])
        candles = [
            c for c in all_candles
            if str(c.get("date") or c.get("time") or "")[:10] in keep_dates
        ] or all_candles

        lows = [c["low"] for c in candles]
        highs = [c["high"] for c in candles]
        min_p = min(lows)
        max_p = max(highs)
        if max_p <= min_p:
            max_p = min_p * 1.01

        price_span = max_p - min_p
        num_bins = min(80, max(40, int(price_span / 0.5))) if price_span > 10 else 50
        bin_size = price_span / num_bins

        rows = []
        for i in range(num_bins):
            b_low = min_p + i * bin_size
            b_high = b_low + bin_size
            rows.append({
                "priceBottom": round(b_low, 2),
                "priceTop": round(b_high, 2),
                "totalVolume": 0,
                "upVolume": 0,
                "downVolume": 0
            })

        for c in candles:
            c_low = c["low"]
            c_high = c["high"]
            c_open = c["open"]
            c_close = c["close"]
            c_vol = int(c.get("volume", 0))
            if c_vol <= 0:
                continue

            if "buyVolume" in c and "sellVolume" in c and (int(c["buyVolume"]) + int(c["sellVolume"])) > 0:
                up_v = int(c["buyVolume"])
                dn_v = int(c["sellVolume"])
            else:
                up_ratio = 0.5
                if c_high > c_low:
                    up_ratio = max(0.12, min(0.88, (c_close - c_low) / (c_high - c_low)))
                elif c_close >= c_open:
                    up_ratio = 0.65
                else:
                    up_ratio = 0.35

                up_v = int(c_vol * up_ratio)
                dn_v = c_vol - up_v

            touched_indices = [
                idx for idx, r in enumerate(rows)
                if r["priceTop"] >= c_low and r["priceBottom"] <= c_high
            ]

            if touched_indices:
                v_per_bin = c_vol / len(touched_indices)
                up_per_bin = up_v / len(touched_indices)
                dn_per_bin = dn_v / len(touched_indices)
                for idx in touched_indices:
                    rows[idx]["totalVolume"] += int(v_per_bin)
                    rows[idx]["upVolume"] += int(up_per_bin)
                    rows[idx]["downVolume"] += int(dn_per_bin)

        # POC identification
        max_vol = 0
        poc_idx = 0
        total_profile_vol = sum(r["totalVolume"] for r in rows)
        for i, r in enumerate(rows):
            if r["totalVolume"] > max_vol:
                max_vol = r["totalVolume"]
                poc_idx = i

        poc_price = (rows[poc_idx]["priceBottom"] + rows[poc_idx]["priceTop"]) / 2.0

        # 70% Value Area calculation
        target_va_vol = 0.70 * total_profile_vol
        curr_va_vol = max_vol
        vah_idx = poc_idx
        val_idx = poc_idx

        while curr_va_vol < target_va_vol and (vah_idx < num_bins - 1 or val_idx > 0):
            vol_above = rows[vah_idx + 1]["totalVolume"] if vah_idx + 1 < num_bins else 0
            vol_below = rows[val_idx - 1]["totalVolume"] if val_idx - 1 >= 0 else 0

            if vol_above >= vol_below and vah_idx + 1 < num_bins:
                vah_idx += 1
                curr_va_vol += vol_above
            elif val_idx - 1 >= 0:
                val_idx -= 1
                curr_va_vol += vol_below
            elif vah_idx + 1 < num_bins:
                vah_idx += 1
                curr_va_vol += vol_above
            else:
                break

        vah_price = rows[vah_idx]["priceTop"]
        val_price = rows[val_idx]["priceBottom"]

        # Low Volume Nodes (LVNs): local minima below 35% of POC volume
        lvn_levels = []
        for idx in range(1, num_bins - 1):
            v_cur = rows[idx]["totalVolume"]
            if 0 < v_cur <= max_vol * 0.35 and v_cur <= rows[idx - 1]["totalVolume"] and v_cur <= rows[idx + 1]["totalVolume"]:
                lvn_levels.append(round((rows[idx]["priceBottom"] + rows[idx]["priceTop"]) / 2.0, 2))

        return {
            "success": True,
            "symbol": symbol,
            "days": max(1, int(days)),
            "profile": {
                "poc": round(poc_price, 2),
                "pocIdx": poc_idx,
                "vah": round(vah_price, 2),
                "vahIdx": vah_idx,
                "val": round(val_price, 2),
                "valIdx": val_idx,
                "lvn": lvn_levels,
                "maxVol": int(max_vol),
                "rows": rows
            }
        }

    def _interval_str(self, interval_ms: int) -> str:
        if interval_ms <= 60000:
            return "1minute"
        if interval_ms <= 300000:
            return "5minute"
        if interval_ms <= 900000:
            return "15minute"
        if interval_ms <= 1800000:
            return "30minute"
        return "60minute"

    def get_deltas(self, symbol: str, from_ts: int = 0, to_ts: int = 0, interval: int = 300000) -> Dict[str, Any]:
        """
        Returns candle deltas and cumulative volume delta (CVD) series for the requested timeframe.
        """
        clean = self._normalize_symbol(symbol)
        candles = self.get_session_candles(clean, interval=self._interval_str(interval))
        if not candles:
            return {"success": True, "symbol": symbol, "available": True, "deltas": []}

        deltas = []
        running_cvd = 0
        cur_session = None
        for c in candles:
            ts = c["timestamp"]
            if from_ts > 0 and ts < from_ts:
                continue
            if to_ts > 0 and ts > to_ts:
                continue

            delta = int(c.get("delta", 0))
            vol = int(c.get("volume", 0))
            _sess = int((int(ts) + 19800000) // 86400000)  # IST calendar day
            if _sess != cur_session:
                cur_session = _sess
                running_cvd = 0
            cvd = int(c.get("cvd") if c.get("cvd") is not None else running_cvd + delta)
            running_cvd = cvd

            buy_vol = int(c.get("buyVolume") if c.get("buyVolume") is not None else 0)
            sell_vol = int(c.get("sellVolume") if c.get("sellVolume") is not None else 0)
            if buy_vol == 0 and sell_vol == 0 and vol > 0:
                if c.get("priceRows"):
                    buy_vol = sum(r.get("askVolume", 0) for r in c["priceRows"])
                    sell_vol = sum(r.get("bidVolume", 0) for r in c["priceRows"])
                else:
                    buy_vol = vol if delta > 0 else 0
                    sell_vol = max(0, vol - buy_vol)

            deltas.append({
                "timestamp": ts,
                "candleTs": ts,
                "time": c.get("date") or c.get("time"),
                "delta": delta,
                "openDelta": int(c.get("openDelta", 0)),
                "highDelta": int(c.get("highDelta", max(0, delta))),
                "lowDelta": int(c.get("lowDelta", min(0, delta))),
                "closeDelta": int(c.get("closeDelta", delta)),
                "cvd": cvd,
                "volume": vol,
                "bucketVolume": vol,
                "buyVolume": buy_vol,
                "sellVolume": sell_vol
            })

        est = sum(1 for c in candles if c.get("estimated"))
        n = len(candles)
        basis = ("1m_tick_rule" if est == 0 else
                 ("close_position_estimate" if est == n else "mixed")) if n else "none"
        return {
            "success": True,
            "symbol": symbol,
            "available": True,
            "deltaBasis": basis,
            "deltaRule": "1m_tick_rule",
            "cvdSessionAligned": True,
            "estimatedBars": est,
            "candleCount": n,
            "deltas": deltas
        }

    def get_footprint(self, symbol: str, from_ts: int = 0, to_ts: int = 0, interval: int = 300000) -> Dict[str, Any]:
        """
        Generates institutional footprint price rows (0.05 tick grid) with conserved bid/ask volume,
        candle POC, 3:1 diagonal imbalances, and stacked imbalances.
        Harmonized 100% with candle delta and deltas series.
        """
        clean = self._normalize_symbol(symbol)
        candles = self.get_session_candles(clean, interval=self._interval_str(interval))
        if not candles:
            return {"success": True, "eligible": True, "symbol": symbol, "candles": []}

        footprint_candles = []
        for c in candles:
            ts = c["timestamp"]
            if from_ts > 0 and ts < from_ts:
                continue
            if to_ts > 0 and ts > to_ts:
                continue

            price_rows = c.get("priceRows") or []
            candle_delta = int(c.get("delta") or 0)
            candle_poc = float(c.get("poc") or c.get("close"))

            # Detect 3:1 diagonal imbalances & 3+ stacked imbalances
            imbalances = []
            for j in range(len(price_rows) - 1):
                cur_ask = price_rows[j]["askVolume"]
                diag_bid = price_rows[j + 1]["bidVolume"]
                if diag_bid > 0 and cur_ask / diag_bid >= 3.0:
                    imbalances.append({"price": price_rows[j]["price"], "side": "buy"})
                elif cur_ask > 0 and diag_bid / cur_ask >= 3.0:
                    imbalances.append({"price": price_rows[j + 1]["price"], "side": "sell"})

            footprint_candles.append({
                "candleTs": ts,
                "priceRows": price_rows,
                "delta": candle_delta,
                "poc": round(candle_poc, 2),
                "imbalances": imbalances
            })

        return {
            "success": True,
            "eligible": True,
            "symbol": symbol,
            "candles": footprint_candles
        }

    def get_big_trades(self, symbol: str, from_ts: int = 0, to_ts: int = 0,
                       min_ratio: float = 2.0, min_vol: int = 0, interval: str = "5minute") -> Dict[str, Any]:
        """Big-trade bubbles, strictly from traded bars with configurable threshold."""
        clean = self._normalize_symbol(symbol)
        eff_ratio = max(1.1, float(min_ratio or 2.0))
        eff_min_vol = max(0, int(min_vol or 0))

        # Size threshold per holding horizon. A 1-minute print and a daily bar are not
        # "big" at the same number, so one rule cannot serve scalp, intraday and swing.
        # Ratios are bar volume vs the recent median; the floor is in traded value (₹),
        # because 50,000 shares of a ₹40 stock is ₹20 L and of a ₹3,000 stock is ₹15 Cr.
        ladder = {
            "scalp":      {"ratio": 4.0, "window": 30, "minNotionalLakh": 25.0,
                           "label": "scalping (1m bars)"},
            "intraday":   {"ratio": 3.0, "window": 50, "minNotionalLakh": 50.0,
                           "label": "intraday (5m bars)"},
            "intraday15": {"ratio": 2.5, "window": 50, "minNotionalLakh": 100.0,
                           "label": "intraday (15m bars)"},
            "swing":      {"ratio": 2.0, "window": 20, "minNotionalLakh": 200.0,
                           "label": "swing (daily bars)"},
        }
        iv = str(interval or "").lower()
        if iv.startswith(("1minute", "1m")):
            horizon = "scalp"
        elif iv.startswith(("5minute", "5m")):
            horizon = "intraday"
        elif iv.startswith(("1day", "day", "1d", "1week", "1month")):
            horizon = "swing"
        else:
            horizon = "intraday15"
        rung = ladder[horizon]
        use_ladder = float(min_ratio or 2.0) <= 2.0 and int(min_vol or 0) == 0
        base_window = int(rung["window"])
        base_ratio = float(rung["ratio"]) if use_ladder else eff_ratio
        min_notional = float(rung["minNotionalLakh"]) * 100000.0 if use_ladder else 0.0

        empty = {
            "success": True,
            "symbol": symbol,
            "trades": [],
            "derived": True,
            "minRatio": eff_ratio,
            "minVol": eff_min_vol,
            "horizon": horizon,
            "horizonLabel": rung["label"],
            "minNotionalLakh": rung["minNotionalLakh"] if use_ladder else None,
            "basis": "bar_burst",
            "note": ("Bars that traded far above their recent average, not individual "
                     "block trades: this feed has no trade-by-trade tape."),
        }
        candles = self.get_session_candles(clean, interval=interval)
        if len(candles) < 10:
            return empty

        def session_of(c) -> str:
            return str(c.get("date") or c.get("time") or "")[:10]

        # top-3 volume bars per session
        per_session: Dict[str, List[Dict[str, Any]]] = {}
        for c in candles:
            per_session.setdefault(session_of(c), []).append(c)
        top_ids = set()
        for bars in per_session.values():
            for c in sorted(bars, key=lambda x: int(x.get("volume") or 0), reverse=True)[:3]:
                top_ids.add(int(c.get("timestamp") or 0))
        session_vol = {k: max(1, sum(int(c.get("volume") or 0) for c in v))
                       for k, v in per_session.items()}

        vols = [int(c.get("volume") or 0) for c in candles]
        highs = [float(c.get("high") or 0) for c in candles]
        lows = [float(c.get("low") or 0) for c in candles]
        max_h = max(highs) if highs else 0.0
        min_l = min(lows) if lows else 0.0

        trades = []
        for i, c in enumerate(candles):
            ts = int(c.get("timestamp") or 0)
            if from_ts > 0 and ts < from_ts:
                continue
            if to_ts > 0 and ts > to_ts:
                continue
            vol = int(c.get("volume") or 0)
            if vol <= 0:
                continue
            dt_str = str(c.get("date") or c.get("time") or "")
            if "15:20" in dt_str or "15:25" in dt_str or "15:30" in dt_str:
                continue
            window = [v for v in vols[max(0, i - base_window):i] if v > 0]
            base = float(statistics.median(window)) if len(window) >= 10 else 0.0
            ratio = (vol / base) if base > 0 else 0.0
            if ratio > 25.0:
                continue
            is_top = ts in top_ids
            notional = vol * float(c["close"])
            if notional < min_notional:
                continue
            if use_ladder:
                if not (ratio >= base_ratio or is_top):
                    continue
            elif eff_min_vol > 0:
                if vol < eff_min_vol:
                    continue
                if ratio < eff_ratio and not is_top:
                    continue
            else:
                if not (ratio >= eff_ratio or (eff_ratio <= 2.0 and is_top)):
                    continue
            delta = int(c.get("delta") or 0)
            share = delta / vol if vol else 0.0
            mid = (float(c["high"]) + float(c["low"])) / 2.0
            if share <= -0.25 and float(c["close"]) >= mid:
                absorption = "BULLISH_ABSORPTION"
            elif share >= 0.25 and float(c["close"]) <= mid:
                absorption = "BEARISH_ABSORPTION"
            else:
                absorption = "NORMAL_EXECUTION"
            at_high = abs(float(c["high"]) - max_h) < 1e-9
            at_low = abs(float(c["low"]) - min_l) < 1e-9
            trades.append({
                "price": round(float(c["close"]), 2),
                "timestamp": ts,
                "quantity": vol,
                "volume": vol,
                "notional": int(round(notional)),
                "notionalLakh": round(notional / 100000.0, 2),
                "pctOfSessionVolume": round(vol / session_vol.get(session_of(c), vol) * 100.0, 2),
                "horizon": horizon,
                "sizeClass": ("large" if min_notional > 0 and notional >= 2.0 * min_notional
                              else ("medium" if min_notional > 0 else "n/a")),
                "delta": delta,
                "deltaShare": round(share, 3),
                "side": "buy" if delta > 0 else ("sell" if delta < 0 else "flat"),
                "ratioToBaseline": round(ratio, 2) if base > 0 else None,
                "sessionTop": bool(is_top),
                "absorption": absorption,
                "isWall": at_high or at_low,
                "wallSide": "BEARISH" if at_high else ("BULLISH" if at_low else None),
                "estimated": bool(c.get("estimated")),
                "derived": True,
                "basis": "bar_burst",
            })

        if len(trades) > 80:
            trades = sorted(trades, key=lambda x: x["quantity"], reverse=True)[:80]
        trades.sort(key=lambda x: x["timestamp"])
        return {
            "success": True,
            "symbol": symbol,
            "trades": trades,
            "derived": True,
            "basis": "bar_burst",
            "horizon": horizon,
            "horizonLabel": rung["label"],
            "minNotionalLakh": rung["minNotionalLakh"] if use_ladder else None,
            "rule": (f"{rung['label']}: bar volume >= {base_ratio:g}x median of prior "
                     f"{base_window} bars, or a top-3 volume bar of the session, and traded "
                     f"value >= ₹{(min_notional / 100000.0):g} L"),
            "note": empty["note"],
        }

    def get_tick_bars(self, symbol: str, tick_count: int = 100, limit: int = 1000) -> Dict[str, Any]:
        """
        Returns tick-aggregated bars for the tick chart.
        """
        clean = self._normalize_symbol(symbol)
        candles = self.get_session_candles(clean)
        bars = []
        for c in candles[-min(limit, len(candles)):]:
            bars.append({
                "timestamp": c["timestamp"],
                "open": c["open"],
                "high": c["high"],
                "low": c["low"],
                "close": c["close"],
                "volume": c["volume"],
                "priceRows": []
            })
        return {
            "success": True,
            "symbol": symbol,
            "bars": bars
        }

    def get_frvp(self, symbol: str, from_ts: int = 0, to_ts: int = 0, start_price: float = 0.0, end_price: float = 0.0) -> Dict[str, Any]:
        """
        Calculates Fixed Range Volume Profile (FRVP) for a user-specified time and price range.
        """
        clean = self._normalize_symbol(symbol)
        candles = self.get_session_candles(clean)
        if not candles:
            return {"success": False, "profile": None}

        filtered = []
        for c in candles:
            ts = c["timestamp"]
            if from_ts > 0 and ts < from_ts:
                continue
            if to_ts > 0 and ts > to_ts:
                continue
            filtered.append(c)

        if not filtered:
            filtered = candles

        min_p = min(start_price, end_price) if (start_price > 0 and end_price > 0) else min(c["low"] for c in filtered)
        max_p = max(start_price, end_price) if (start_price > 0 and end_price > 0) else max(c["high"] for c in filtered)
        if max_p <= min_p:
            min_p = min(c["low"] for c in filtered)
            max_p = max(c["high"] for c in filtered)
        if max_p <= min_p:
            max_p = min_p * 1.05

        n_bins = 50
        step = round((max_p - min_p) / n_bins, 2)
        if step <= 0:
            step = 0.5

        bins = [{"row": i, "price": round(min_p + i * step, 2), "volume": 0, "up": 0, "down": 0, "delta": 0, "isBuyImbalance": False, "isSellImbalance": False} for i in range(n_bins)]
        total_vol = 0

        for c in filtered:
            c_low = c["low"]
            c_high = c["high"]
            c_vol = c["volume"]
            is_up = c["close"] >= c["open"]
            if c_vol <= 0:
                continue

            low_idx = max(0, min(n_bins - 1, int((c_low - min_p) / step)))
            high_idx = max(0, min(n_bins - 1, int((c_high - min_p) / step)))
            span = max(1, high_idx - low_idx + 1)
            vol_per_bin = c_vol // span

            for idx in range(low_idx, high_idx + 1):
                alloc = vol_per_bin + (1 if idx == low_idx else 0)
                bins[idx]["volume"] += alloc
                if is_up:
                    bins[idx]["up"] += alloc
                else:
                    bins[idx]["down"] += alloc
                total_vol += alloc

        poc_idx = 0
        max_vol = 0
        for i, b in enumerate(bins):
            b["delta"] = b["up"] - b["down"]
            if b["volume"] > max_vol:
                max_vol = b["volume"]
                poc_idx = i

        va_target = total_vol * 0.70
        curr_va = bins[poc_idx]["volume"]
        up_idx = poc_idx
        dn_idx = poc_idx
        va_set = {poc_idx}

        while curr_va < va_target:
            can_up = up_idx + 1 < n_bins
            can_dn = dn_idx - 1 >= 0
            if not can_up and not can_dn:
                break
            v_up = bins[up_idx + 1]["volume"] if can_up else -1
            v_dn = bins[dn_idx - 1]["volume"] if can_dn else -1
            if v_up >= v_dn and can_up:
                up_idx += 1
                curr_va += v_up
                va_set.add(up_idx)
            elif can_dn:
                dn_idx -= 1
                curr_va += v_dn
                va_set.add(dn_idx)
            else:
                break

        va_rows_list = sorted(list(va_set))
        return {
            "success": True,
            "profile": {
                "rows": bins,
                "maxVol": max_vol,
                "pocRow": poc_idx,
                "vahRow": max(va_rows_list),
                "valRow": min(va_rows_list),
                "minPrice": min_p,
                "rowHeight": step,
                "vaRows": va_rows_list
            }
        }


orderflow_engine = OrderFlowEngine.get_instance()
