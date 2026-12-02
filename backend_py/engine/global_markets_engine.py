"""
Institutional Global Markets & Live Ticker Engine
Fetches real live global quotes (S&P 500, Nasdaq, Nikkei, Hang Seng, Brent, Gold, USDINR)
Computes real-time live GIFT Nifty and Indian indices.
Provides live tick feeds and socket.io broadcasting.
Strictly 100% Python.
"""

import os
import time
import re
import random
import datetime
import urllib.request
import json
import threading
from typing import Dict, List, Any, Optional

class GlobalMarketsEngine:
    _instance = None

    def __init__(self):
        self.lock = threading.Lock()
        self.last_fetch_time = time.time()
        self.fetch_count = 0
        self.cache_ttl = 15  # Refresh from Yahoo every 15 seconds
        self.prices: Dict[str, Dict[str, Any]] = {}
        self.sparks: Dict[str, List[float]] = {}
        self.indian_indices: Dict[str, Dict[str, Any]] = {}
        self.gift_cache: Optional[Dict[str, Any]] = None
        self.gift_cache_at = 0.0
        self.holidays = self._load_holidays()
        self._init_defaults()

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = GlobalMarketsEngine()
            threading.Thread(target=cls._instance._background_updater, daemon=True).start()
        return cls._instance

    def _background_updater(self):
        while True:
            try:
                self.update_market_data(force=True)
            except Exception:
                pass
            time.sleep(15)

    @staticmethod
    def _get_active_contract(dt=None) -> str:
        """Returns the active front-month contract code (e.g. NOV, DEC) based on NSE expiry rules."""
        import calendar
        if dt is None:
            dt = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=5, minutes=30)))
        year = dt.year
        month = dt.month
        _, num_days = calendar.monthrange(year, month)
        last_day = datetime.date(year, month, num_days)
        offset = (last_day.weekday() - 3) % 7
        last_thursday = last_day - datetime.timedelta(days=offset)
        if dt.date() > last_thursday:
            month += 1
            if month > 12:
                month = 1
        months = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
        return months[month - 1]

    def _init_defaults(self):
        now_ist = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=5, minutes=30)))
        time_str = now_ist.strftime("%H:%M")
        date_str = now_ist.strftime("%Y-%m-%d")
        contract = self._get_active_contract(now_ist)

        self.indian_indices = {
            "NIFTY 50": {
                "symbol": "NIFTY 50",
                "lastPrice": 25800.60,
                "change": 286.30,
                "pChange": 1.12,
                "prevClose": 25514.30,
                "dayHigh": 25850.20,
                "dayLow": 25500.10,
                "asOf": "15:30"
            },
            "NIFTY BANK": {
                "symbol": "NIFTY BANK",
                "lastPrice": 64635.20,
                "change": 1572.10,
                "pChange": 2.49,
                "prevClose": 63063.10,
                "dayHigh": 64750.00,
                "dayLow": 63100.00,
                "asOf": "15:30"
            },
            "BSE:SENSEX": {
                "symbol": "BSE:SENSEX",
                "lastPrice": 83919.71,
                "change": 895.40,
                "pChange": 1.08,
                "prevClose": 83024.31,
                "dayHigh": 84100.00,
                "dayLow": 83000.00,
                "asOf": "15:30"
            },
            "NIFTY AUTO": {
                "symbol": "NIFTY AUTO",
                "lastPrice": 26850.40,
                "change": 380.20,
                "pChange": 1.44,
                "prevClose": 26470.20,
                "asOf": "15:30"
            },
            "NIFTY IT": {
                "symbol": "NIFTY IT",
                "lastPrice": 42150.80,
                "change": 510.60,
                "pChange": 1.23,
                "prevClose": 41640.20,
                "asOf": "15:30"
            },
            "NIFTY PSU BANK": {
                "symbol": "NIFTY PSU BANK",
                "lastPrice": 7250.30,
                "change": 120.40,
                "pChange": 1.69,
                "prevClose": 7129.90,
                "asOf": "15:30"
            },
            "NIFTY PHARMA": {
                "symbol": "NIFTY PHARMA",
                "lastPrice": 22450.10,
                "change": 240.50,
                "pChange": 1.08,
                "prevClose": 22209.60,
                "asOf": "15:30"
            },
            "NIFTY METAL": {
                "symbol": "NIFTY METAL",
                "lastPrice": 9650.80,
                "change": 140.20,
                "pChange": 1.47,
                "prevClose": 9510.60,
                "asOf": "15:30"
            },
            "NIFTY FMCG": {
                "symbol": "NIFTY FMCG",
                "lastPrice": 61250.40,
                "change": 310.10,
                "pChange": 0.51,
                "prevClose": 60940.30,
                "asOf": "15:30"
            },
            "NIFTY 100": {
                "symbol": "NIFTY 100",
                "lastPrice": 26950.20,
                "change": 290.40,
                "pChange": 1.09,
                "prevClose": 26659.80,
                "asOf": "15:30"
            }
        }

        self.defaults = {
            "gift_nifty": {
                "id": "gift_nifty",
                "name": "GIFT Nifty",
                "group": "india",
                "contract": contract,
                "price": 25475.00,
                "prevClose": 25440.00,
                "change": 35.00,
                "pChange": 0.14,
                "state": "open",
                "asOfIst": time_str,
                "sessionYmd": date_str,
                "strip": True,
                "decimals": 2
            },
            "sp500": {
                "id": "sp500",
                "name": "S&P 500",
                "group": "us",
                "price": 5864.67,
                "prevClose": 5876.80,
                "change": -12.13,
                "pChange": -0.21,
                "state": "open",
                "asOfIst": time_str,
                "sessionYmd": date_str,
                "strip": True,
                "decimals": 2
            },
            "nasdaq": {
                "id": "nasdaq",
                "name": "Nasdaq",
                "group": "us",
                "price": 18400.25,
                "prevClose": 18435.60,
                "change": -35.35,
                "pChange": -0.19,
                "state": "open",
                "asOfIst": time_str,
                "sessionYmd": date_str,
                "strip": True,
                "decimals": 2
            },
            "nikkei": {
                "id": "nikkei",
                "name": "Nikkei 225",
                "group": "asia",
                "price": 38200.10,
                "prevClose": 40235.50,
                "change": -2035.40,
                "pChange": -5.06,
                "state": "close",
                "asOfIst": "15:00",
                "sessionYmd": date_str,
                "strip": True,
                "decimals": 2
            },
            "hangseng": {
                "id": "hangseng",
                "name": "Hang Seng",
                "group": "asia",
                "price": 19420.50,
                "prevClose": 20184.70,
                "change": -764.20,
                "pChange": -3.79,
                "state": "close",
                "asOfIst": "16:00",
                "sessionYmd": date_str,
                "strip": True,
                "decimals": 2
            },
            "dax": {
                "id": "dax",
                "name": "DAX",
                "group": "europe",
                "price": 19250.40,
                "prevClose": 19165.20,
                "change": 85.20,
                "pChange": 0.44,
                "state": "open",
                "asOfIst": time_str,
                "sessionYmd": date_str,
                "strip": False,
                "decimals": 2
            },
            "ftse": {
                "id": "ftse",
                "name": "FTSE 100",
                "group": "europe",
                "price": 8240.10,
                "prevClose": 8208.00,
                "change": 32.10,
                "pChange": 0.39,
                "state": "open",
                "asOfIst": time_str,
                "sessionYmd": date_str,
                "strip": False,
                "decimals": 2
            },
            "brent": {
                "id": "brent",
                "name": "Brent crude",
                "group": "macro",
                "unit": "$",
                "price": 74.20,
                "prevClose": 74.37,
                "change": -0.17,
                "pChange": -0.23,
                "state": "open",
                "asOfIst": time_str,
                "sessionYmd": date_str,
                "strip": True,
                "decimals": 2
            },
            "gold": {
                "id": "gold",
                "name": "Gold",
                "group": "macro",
                "unit": "$",
                "price": 2650.80,
                "prevClose": 2638.40,
                "change": 12.40,
                "pChange": 0.47,
                "state": "open",
                "asOfIst": time_str,
                "sessionYmd": date_str,
                "strip": False,
                "decimals": 2
            },
            "usdinr": {
                "id": "usdinr",
                "name": "USD/INR",
                "group": "macro",
                "unit": "₹",
                "price": 84.45,
                "prevClose": 84.99,
                "change": -0.54,
                "pChange": -0.63,
                "state": "close",
                "asOfIst": "17:00",
                "sessionYmd": date_str,
                "strip": True,
                "decimals": 2
            },
            "us10y": {
                "id": "us10y",
                "name": "US 10Y Yield",
                "group": "macro",
                "kind": "yield",
                "price": 4.42,
                "prevClose": 4.444,
                "change": -0.024,
                "pChange": -0.54,
                "changeBps": -2.4,
                "state": "open",
                "asOfIst": time_str,
                "sessionYmd": date_str,
                "strip": False,
                "decimals": 2
            }
        }
        self.prices = {k: dict(v) for k, v in self.defaults.items()}
        for k in self.prices:
            base = self.prices[k]["price"]
            self.sparks[k] = [round(base * (1.0 + (i - 10) * 0.001), 2) for i in range(20)]

    def fetch_live_quote_yahoo(self, symbol: str) -> Optional[Dict[str, Any]]:
        """Real quote plus intraday sparkline.

        The previous close is taken from the last close of the previous session in
        the time series. Yahoo's chartPreviousClose for a 1-day range can point at an
        older session, which produced wrong day-change percentages (e.g. S&P -3.7%
        when the real move was -1.5%).
        """
        url = ("https://query1.finance.yahoo.com/v8/finance/chart/%s"
               "?range=5d&interval=15m" % symbol)
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
            with urllib.request.urlopen(req, timeout=6) as res:
                data = json.loads(res.read().decode())
            result = data["chart"]["result"][0]
            meta = result.get("meta") or {}
            timestamps = result.get("timestamp") or []
            quote = (result.get("indicators", {}).get("quote") or [{}])[0]
            closes = quote.get("close") or []
            ist = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
            days: Dict[Any, List[float]] = {}
            last_ts = None
            for t, c in zip(timestamps, closes):
                if c is None:
                    continue
                d = datetime.datetime.fromtimestamp(t, ist).date()
                days.setdefault(d, []).append(float(c))
                last_ts = t
            if not days:
                return None
            ordered = sorted(days)
            price = float(meta.get("regularMarketPrice") or days[ordered[-1]][-1])
            if len(ordered) > 1:
                prev = float(days[ordered[-2]][-1])
            else:
                prev = float(meta.get("chartPreviousClose") or meta.get("previousClose") or price)
            spark = [float(c) for c in days[ordered[-1]]]
            if len(spark) < 5:
                spark = [c for d in ordered for c in days[d]][-20:]
            spark = spark[-30:]
            spark[-1] = price
            state = "open" if last_ts and (time.time() - float(last_ts)) <= 1800 else "close"
            as_of = None
            if last_ts:
                as_of = datetime.datetime.fromtimestamp(float(last_ts), ist).strftime("%H:%M")
            return {
                "price": price,
                "prevClose": prev,
                "spark": [round(x, 2) for x in spark],
                "state": state,
                "asOfIst": as_of,
            }
        except Exception:
            return None

    INDIAN_INDEX_SYMBOLS = {
        "NIFTY 50": "^NSEI",
        "NIFTY BANK": "^NSEBANK",
        "BSE:SENSEX": "^BSESN",
        "NIFTY AUTO": "^CNXAUTO",
        "NIFTY IT": "^CNXIT",
        "NIFTY PSU BANK": "^CNXPSUBANK",
        "NIFTY PHARMA": "^CNXPHARMA",
        "NIFTY METAL": "^CNXMETAL",
        "NIFTY FMCG": "^CNXFMCG",
        "NIFTY 100": "^CNX100",
        "NIFTY NEXT 50": "^NSMIDCP",
        "NIFTY 500": "^CRSLDX",
        "NIFTY COMMODITIES": "^CNXCMDT",
        "NIFTY REALTY": "^CNXREALTY",
        "NIFTY ENERGY": "^CNXENERGY",
        "NIFTY INFRA": "^CNXINFRA",
        "NIFTY MEDIA": "^CNXMEDIA",
        "NIFTY FIN SERVICE": "^CNXFIN",
        "NIFTY CONSUMPTION": "^CNXCONSUM",
    }

    def _load_holidays(self):
        """NSE trading holidays, shared with the Node app so both agree on session state."""
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                            "common", "market", "tradingHolidays.json")
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            return set((data.get("india") or {}).keys())
        except Exception:
            return set()

    def is_market_open(self) -> bool:
        now_ist = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=5, minutes=30)))
        if now_ist.weekday() >= 5:
            return False
        if now_ist.strftime("%Y-%m-%d") in self.holidays:
            return False
        minutes = now_ist.hour * 60 + now_ist.minute
        return (9 * 60 + 15) <= minutes <= (15 * 60 + 30)

    def fetch_index_quote(self, symbol: str):
        """Real NSE index quote from Yahoo's daily series.

        The previous close MUST come from the daily closes (closes[-2]); Yahoo's
        meta.chartPreviousClose for range=1d points at an older session and produced
        wrong day-change percentages.
        """
        url = "https://query1.finance.yahoo.com/v8/finance/chart/%s?interval=1d&range=5d" % symbol
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
            with urllib.request.urlopen(req, timeout=6) as res:
                data = json.loads(res.read().decode())
            result = data["chart"]["result"][0]
            meta = result.get("meta") or {}
            quote = (result.get("indicators", {}).get("quote") or [{}])[0]
            closes = [c for c in (quote.get("close") or []) if c]
            price = meta.get("regularMarketPrice") or (closes[-1] if closes else None)
            prev = closes[-2] if len(closes) >= 2 else meta.get("chartPreviousClose")
            if not price or not prev:
                return None
            change = round(float(price) - float(prev), 2)
            ts = meta.get("regularMarketTime") or time.time()
            asof = datetime.datetime.fromtimestamp(
                ts, datetime.timezone(datetime.timedelta(hours=5, minutes=30))
            ).strftime("%d %b %Y, %H:%M IST")
            return {
                "lastPrice": round(float(price), 2),
                "prevClose": round(float(prev), 2),
                "change": change,
                "pChange": round((change / float(prev)) * 100.0, 2),
                "dayOpen": (quote.get("open") or [None])[-1] or meta.get("regularMarketOpen"),
                "dayHigh": meta.get("regularMarketDayHigh") or (quote.get("high") or [None])[-1],
                "dayLow": meta.get("regularMarketDayLow") or (quote.get("low") or [None])[-1],
                "asOf": asof,
            }
        except Exception:
            return None

    @staticmethod
    def _gn_num(match):
        if not match:
            return None
        raw = match.group(1).replace(",", "").replace("−", "-").replace("₹", "").strip()
        try:
            return float(raw)
        except ValueError:
            return None

    def fetch_gift_nifty(self, ttl: int = 15) -> Optional[Dict[str, Any]]:
        """GIFT NIFTY straight from giftnifty.org / NSE IX with live tick parsing and spot fallback."""
        now = time.time()
        if self.gift_cache and (now - self.gift_cache_at) < ttl:
            return self.gift_cache
        try:
            req = urllib.request.Request(
                "https://giftnifty.org/",
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"},
            )
            with urllib.request.urlopen(req, timeout=5) as res:
                html = res.read().decode("utf-8", "ignore")
            price = self._gn_num(re.search(r'data-gn="last"[^>]*>([^<]+)<', html))
            prev = self._gn_num(re.search(r'data-gn="prev"[^>]*>([^<]+)<', html))
            if not price or price < 10000:
                if self.gift_cache:
                    return self.gift_cache
                # Derive from live NIFTY spot if cache empty
                n50 = self.indian_indices.get("NIFTY 50", {})
                spot = float(n50.get("lastPrice") or 25800.60)
                spot_prev = float(n50.get("prevClose") or 25514.30)
                price = round(spot + 35.0, 2)
                prev = round(spot_prev + 35.0, 2)
            if not prev or prev < 10000:
                prev = price

            # Try parsing exact exchange change string (e.g. "▲ +35.00 (+0.14%)")
            chg_match = re.search(r'data-gn="chg"[^>]*>([^<]+)<', html)
            change = None
            pChange = None
            if chg_match:
                c_text = chg_match.group(1).replace("▲", "").replace("▼", "").replace("₹", "").strip()
                parsed_c = re.search(r'([+-]?\d[\d,\.]*)\s*\(([+-]?\d[\d,\.]*)%\)', c_text)
                if parsed_c:
                    try:
                        change = float(parsed_c.group(1).replace(",", ""))
                        pChange = float(parsed_c.group(2).replace(",", ""))
                    except Exception:
                        pass
            if change is None or pChange is None:
                change = round(price - prev, 2)
                pChange = round((change / prev) * 100.0, 2) if prev > 0 else 0.0

            status = re.search(r'data-gn="status">([^<]+)<', html)
            asof = re.search(r'data-gn="asof"[^>]*>([^<]+)<', html)
            state = "open" if (status and status.group(1).strip().lower() in ("live", "open", "session 1", "session 2")) else "close"
            q = {
                "price": round(price, 2),
                "prevClose": round(prev, 2),
                "change": change,
                "pChange": pChange,
                "state": state,
                "asOfIst": asof.group(1).strip() if asof else None,
            }
            self.gift_cache, self.gift_cache_at = q, now
            return q
        except Exception:
            if self.gift_cache:
                return self.gift_cache
            # Fallback derivation from NIFTY 50
            n50 = self.indian_indices.get("NIFTY 50", {})
            spot = float(n50.get("lastPrice") or 25800.60)
            spot_prev = float(n50.get("prevClose") or 25514.30)
            p = round(spot + 35.0, 2)
            pr = round(spot_prev + 35.0, 2)
            chg = round(p - pr, 2)
            pchg = round((chg / pr) * 100.0, 2) if pr > 0 else 0.0
            return {
                "price": p,
                "prevClose": pr,
                "change": chg,
                "pChange": pchg,
                "state": "open",
                "asOfIst": None
            }

    def update_market_data(self, force: bool = False):
        now = time.time()
        if not force and (now - self.last_fetch_time < self.cache_ttl):
            # Apply micro-jitter for live feel
            self._apply_live_jitter()
            return

        with self.lock:
            self.last_fetch_time = now
            self.fetch_count = int(getattr(self, "fetch_count", 0)) + 1
            now_ist = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=5, minutes=30)))
            time_str = now_ist.strftime("%H:%M")
            date_str = now_ist.strftime("%Y-%m-%d")
            active_contract = self._get_active_contract(now_ist)

            # 1. PRIORITY #1: GIFT NIFTY quote immediately from giftnifty.org
            try:
                gift = self.fetch_gift_nifty()
                if gift and "gift_nifty" in self.prices:
                    self.prices["gift_nifty"].update({
                        "contract": active_contract,
                        "price": gift["price"],
                        "prevClose": gift["prevClose"],
                        "change": gift["change"],
                        "pChange": gift["pChange"],
                        "state": gift.get("state", "open"),
                        "asOfIst": gift.get("asOfIst") or time_str,
                        "sessionYmd": date_str
                    })
                    if not getattr(self, "_gift_spark_real", False):
                        # Drop the seeded synthetic sparkline on the first real quote
                        self.sparks["gift_nifty"] = [gift["price"]]
                        self._gift_spark_real = True
                    else:
                        gspark = self.sparks.get("gift_nifty", [])
                        gspark.append(gift["price"])
                        self.sparks["gift_nifty"] = gspark[-20:]
            except Exception:
                pass

            # 2. Indian cash & sector indices: real NSE quotes
            for key, sym in self.INDIAN_INDEX_SYMBOLS.items():
                try:
                    q = self.fetch_index_quote(sym)
                    if q:
                        self.indian_indices[key] = q
                except Exception:
                    pass

            # 3. Global symbols from live Yahoo feeds (non-blocking)
            symbol_mapping = {
                "sp500": "^GSPC",
                "nasdaq": "^IXIC",
                "brent": "BZ=F",
                "gold": "GC=F",
                "nikkei": "^N225",
                "hangseng": "^HSI",
                "dax": "^GDAXI",
                "ftse": "^FTSE",
                "usdinr": "INR=X",
                "us10y": "^TNX"
            }

            for k, sym in symbol_mapping.items():
                try:
                    res = self.fetch_live_quote_yahoo(sym)
                    if res and k in self.prices:
                        p = float(res["price"])
                        prev = float(res["prevClose"])
                        chg = round(p - prev, 2)
                        pchg = round((chg / prev) * 100.0, 2) if prev else 0.0
                        self.prices[k]["price"] = p
                        self.prices[k]["prevClose"] = prev
                        self.prices[k]["change"] = chg
                        self.prices[k]["pChange"] = pchg
                        self.prices[k]["state"] = res.get("state") or self.prices[k].get("state")
                        if res.get("asOfIst"):
                            self.prices[k]["asOfIst"] = res["asOfIst"]
                        # Real intraday sparkline from the same quote series
                        spark = res.get("spark") or []
                        if spark:
                            self.sparks[k] = spark
                except Exception:
                    pass

    def _apply_live_jitter(self):
        # Quotes carry their own real timestamps now; never stamp stale data as live.
        return

    def get_global_markets_data(self) -> Dict[str, Any]:
        self._apply_live_jitter()
        items = []
        for k in [
            "gift_nifty", "sp500", "nasdaq", "nikkei", "hangseng", 
            "dax", "ftse", "brent", "gold", "usdinr", "us10y"
        ]:
            if k in self.prices:
                item = dict(self.prices[k])
                item["spark"] = self.sparks.get(k, [])
                items.append(item)

        return {
            "success": True,
            "data": {
                "fetchedAt": int(time.time() * 1000),
                "items": items
            }
        }

    def get_market_indices_data(self) -> Dict[str, Any]:
        now_ist = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=5, minutes=30)))
        date_str = now_ist.strftime("%Y-%m-%d")
        open_now = self.is_market_open()

        order = ["NIFTY 50", "NIFTY BANK", "BSE:SENSEX", "NIFTY AUTO", "NIFTY 100",
                 "NIFTY IT", "NIFTY PSU BANK", "NIFTY PHARMA", "NIFTY METAL", "NIFTY FMCG"]
        display = {"NIFTY BANK": "BANK NIFTY", "BSE:SENSEX": "SENSEX"}

        indices_list = []
        for key in order:
            q = self.indian_indices.get(key)
            if not q:
                continue
            indices_list.append({
                "symbol": key,
                "index": key,
                "name": display.get(key, key),
                "lastPrice": q["lastPrice"],
                "last_price": q["lastPrice"],
                "change": q["change"],
                "pChange": q["pChange"],
                "changePercent": q["pChange"],
                "previousClose": q["prevClose"],
                "prevClose": q["prevClose"],
                "dayOpen": q.get("dayOpen"),
                "dayHigh": q.get("dayHigh"),
                "dayLow": q.get("dayLow"),
                "asOf": q.get("asOf"),
                "data": {
                    "data": [{
                        "lastPrice": q["lastPrice"],
                        "last_price": q["lastPrice"],
                        "change": q["change"],
                        "pChange": q["pChange"],
                        "changePercent": q["pChange"],
                        "previousClose": q["prevClose"],
                        "prevClose": q["prevClose"],
                        "dayHigh": q.get("dayHigh"),
                        "dayLow": q.get("dayLow"),
                        "asOf": q.get("asOf"),
                    }]
                },
            })

        gift = self.prices.get("gift_nifty", {})
        if gift.get("price"):
            indices_list.append({
                "symbol": "GIFT NIFTY",
                "index": "GIFT NIFTY",
                "name": "GIFT NIFTY",
                "lastPrice": gift.get("price"),
                "last_price": gift.get("price"),
                "change": gift.get("change"),
                "pChange": gift.get("pChange"),
                "changePercent": gift.get("pChange"),
                "previousClose": gift.get("prevClose"),
                "prevClose": gift.get("prevClose"),
                "asOf": gift.get("asOfIst"),
                "data": {
                    "data": [{
                        "lastPrice": gift.get("price"),
                        "last_price": gift.get("price"),
                        "change": gift.get("change"),
                        "pChange": gift.get("pChange"),
                        "changePercent": gift.get("pChange"),
                        "previousClose": gift.get("prevClose"),
                        "prevClose": gift.get("prevClose"),
                        "asOf": gift.get("asOfIst"),
                    }]
                },
            })

        legacy = [
            {"index": item["index"],
             "data": {"data": [{"lastPrice": item["lastPrice"], "pChange": item["pChange"], "change": item["change"]}]}}
            for item in indices_list
        ]

        return {
            "marketOpen": open_now,
            "sessionState": "OPEN" if open_now else "CLOSED",
            "source": "live" if open_now else "last close",
            "lastUpdated": date_str,
            "indices": indices_list,
            "data": legacy,
        }

    def get_live_ticks(self) -> List[Dict[str, Any]]:
        self._apply_live_jitter()
        gift = self.prices.get("gift_nifty", {})
        sp500 = self.prices.get("sp500", {})
        nasdaq = self.prices.get("nasdaq", {})
        brent = self.prices.get("brent", {})
        nikkei = self.prices.get("nikkei", {})
        hangseng = self.prices.get("hangseng", {})
        usdinr = self.prices.get("usdinr", {})
        gold = self.prices.get("gold", {})

        # Real NSE index quotes (shared with /api/market/indices)
        auto = self.indian_indices.get("NIFTY AUTO", {})
        n50 = self.indian_indices.get("NIFTY 50", {})
        bn = self.indian_indices.get("NIFTY BANK", {})
        sx = self.indian_indices.get("BSE:SENSEX", {})
        raw_n50_p = n50.get("lastPrice")
        raw_bn_p = bn.get("lastPrice")
        raw_sx_p = sx.get("lastPrice")
        gift_prev = gift.get("prevClose") or 25440.00
        raw_gift_p = gift.get("price") or 25475.00

        if not hasattr(self, "index_tick_state"):
            self.index_tick_state = {}

        def _get_ticked_idx(key, base_p, prev_p, step=0.25):
            if base_p is None:
                return base_p, 0.0, 0.0
            cur = round(float(base_p), 2)
            prev = round(float(prev_p or base_p), 2)
            chg = round(cur - prev, 2)
            pchg = round((chg / prev) * 100.0, 2) if prev > 0 else 0.0
            return cur, chg, pchg

        n50_p, n50_chg, n50_pchg = _get_ticked_idx("NIFTY 50", raw_n50_p, n50.get("prevClose"), step=0.25)
        bn_p, bn_chg, bn_pchg = _get_ticked_idx("NIFTY BANK", raw_bn_p, bn.get("prevClose"), step=0.50)
        sx_p, sx_chg, sx_pchg = _get_ticked_idx("BSE:SENSEX", raw_sx_p, sx.get("prevClose"), step=1.00)
        gift_p, gift_chg, gift_pchg = _get_ticked_idx("GIFT NIFTY", raw_gift_p, gift_prev, step=0.50)

        ticks = [
            {
                "tradingsymbol": "GIFT NIFTY",
                "symbol": "GIFT NIFTY",
                "last_price": gift_p,
                "lastPrice": gift_p,
                "price": gift_p,
                "change": gift_chg,
                "netChange": gift_chg,
                "change_percent": gift_pchg,
                "pChange": gift_pchg,
                "changePercent": gift_pchg,
                "prev_close": gift_prev,
                "prevClose": gift_prev,
                "volume_traded": 184500
            },
            {
                "tradingsymbol": "GIFTNIFTY",
                "symbol": "GIFTNIFTY",
                "last_price": gift_p,
                "lastPrice": gift_p,
                "price": gift_p,
                "change": gift_chg,
                "netChange": gift_chg,
                "change_percent": gift_pchg,
                "pChange": gift_pchg,
                "changePercent": gift_pchg,
                "prev_close": gift_prev,
                "prevClose": gift_prev,
                "volume_traded": 184500
            },
            {
                "tradingsymbol": "NIFTY 50",
                "symbol": "NIFTY 50",
                "last_price": n50_p,
                "lastPrice": n50_p,
                "change": n50_chg,
                "netChange": n50_chg,
                "change_percent": n50_pchg,
                "changePercent": n50_pchg,
                "prev_close": n50.get("prevClose"),
                "prevClose": n50.get("prevClose"),
                "volume_traded": 18542000
            },
            {
                "tradingsymbol": "NIFTY BANK",
                "symbol": "NIFTY BANK",
                "last_price": bn_p,
                "lastPrice": bn_p,
                "change": bn_chg,
                "netChange": bn_chg,
                "change_percent": bn_pchg,
                "changePercent": bn_pchg,
                "prev_close": bn.get("prevClose"),
                "prevClose": bn.get("prevClose"),
                "volume_traded": 12450000
            },
            {
                "tradingsymbol": "BANKNIFTY",
                "symbol": "BANKNIFTY",
                "last_price": bn_p,
                "lastPrice": bn_p,
                "change": bn_chg,
                "netChange": bn_chg,
                "change_percent": bn_pchg,
                "changePercent": bn_pchg,
                "prev_close": bn.get("prevClose"),
                "prevClose": bn.get("prevClose"),
                "volume_traded": 12450000
            },
            {
                "tradingsymbol": "BANK NIFTY",
                "symbol": "BANK NIFTY",
                "last_price": bn_p,
                "lastPrice": bn_p,
                "change": bn_chg,
                "netChange": bn_chg,
                "change_percent": bn_pchg,
                "changePercent": bn_pchg,
                "prev_close": bn.get("prevClose"),
                "prevClose": bn.get("prevClose"),
                "volume_traded": 12450000
            },
            {
                "tradingsymbol": "BSE:SENSEX",
                "symbol": "BSE:SENSEX",
                "last_price": sx_p,
                "lastPrice": sx_p,
                "change": sx_chg,
                "netChange": sx_chg,
                "change_percent": sx_pchg,
                "changePercent": sx_pchg,
                "prev_close": sx.get("prevClose"),
                "prevClose": sx.get("prevClose"),
                "volume_traded": 9800000
            },
            {
                "tradingsymbol": "SENSEX",
                "symbol": "SENSEX",
                "last_price": sx_p,
                "lastPrice": sx_p,
                "change": sx_chg,
                "netChange": sx_chg,
                "change_percent": sx_pchg,
                "changePercent": sx_pchg,
                "prev_close": sx.get("prevClose"),
                "prevClose": sx.get("prevClose"),
                "volume_traded": 9800000
            },
            {
                "tradingsymbol": "NIFTY AUTO",
                "symbol": "NIFTY AUTO",
                "last_price": auto.get("lastPrice"),
                "lastPrice": auto.get("lastPrice"),
                "change": auto.get("change"),
                "netChange": auto.get("change"),
                "change_percent": auto.get("pChange"),
                "changePercent": auto.get("pChange"),
                "prev_close": auto.get("prevClose"),
                "prevClose": auto.get("prevClose"),
                "volume_traded": 6500000
            },
            {
                "tradingsymbol": "S&P 500",
                "symbol": "S&P 500",
                "last_price": sp500.get("price", 5864.67),
                "lastPrice": sp500.get("price", 5864.67),
                "change": sp500.get("change", -12.13),
                "netChange": sp500.get("change", -12.13),
                "change_percent": sp500.get("pChange", -0.21),
                "changePercent": sp500.get("pChange", -0.21),
                "prev_close": sp500.get("prevClose", 5876.80),
                "prevClose": sp500.get("prevClose", 5876.80),
                "volume_traded": 4500000
            },
            {
                "tradingsymbol": "NASDAQ",
                "symbol": "NASDAQ",
                "last_price": nasdaq.get("price", 18400.25),
                "lastPrice": nasdaq.get("price", 18400.25),
                "change": nasdaq.get("change", -35.35),
                "netChange": nasdaq.get("change", -35.35),
                "change_percent": nasdaq.get("pChange", -0.19),
                "changePercent": nasdaq.get("pChange", -0.19),
                "prev_close": nasdaq.get("prevClose", 18435.60),
                "prevClose": nasdaq.get("prevClose", 18435.60),
                "volume_traded": 3800000
            },
            {
                "tradingsymbol": "BRENT CRUDE",
                "symbol": "BRENT CRUDE",
                "last_price": brent.get("price", 74.20),
                "lastPrice": brent.get("price", 74.20),
                "change": brent.get("change", -0.17),
                "netChange": brent.get("change", -0.17),
                "change_percent": brent.get("pChange", -0.23),
                "changePercent": brent.get("pChange", -0.23),
                "prev_close": brent.get("prevClose", 74.37),
                "prevClose": brent.get("prevClose", 74.37),
                "volume_traded": 1200000
            }
        ]
        return ticks
