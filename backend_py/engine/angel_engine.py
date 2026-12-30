"""
Angel One SmartAPI Engine for OpenAlgo
Direct REST API Integration with Angel One for:
- User Profile & RMS Funds
- Portfolio Holdings & Positions
- Live Market Quotes (Batch Quote API)
- Historical OHLCV Candle Data
- Auto TOTP Authentication & Session Refresh

Strictly 100% Python.
"""

import os
import json
import time
import re
import threading
import datetime
from typing import Dict, List, Any, Optional
import requests
import pyotp

# Index tokens are not in the scrip master, so get_quotes() and the candle fetch
# resolve them from here. Without this the index symbols were skipped by every
# quote batch and NIFTY / BANKNIFTY stayed on whatever the last REST snapshot said.
INDEX_TOKENS = {
    "NIFTY": "99926000",
    "NIFTY 50": "99926000",
    "NIFTY50": "99926000",
    "NIFTY BANK": "99926009",
    "BANKNIFTY": "99926009",
    "BANK NIFTY": "99926009",
    "NIFTY IT": "99926008",
    "NIFTY 500": "99926004",
    "NIFTY AUTO": "99926029",
    "NIFTY FMCG": "99926021",
    "NIFTY PHARMA": "99926023",
    "NIFTY METAL": "99926030",
    "FINNIFTY": "99926037",
    "SENSEX": "99919000",
    "BSE:SENSEX": "99919000",
}


class AngelEngine:
    _instance = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super(AngelEngine, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if getattr(self, "_initialized", False):
            return

        self.api_key = os.getenv("ANGEL_API_KEY", "oSWfzMeN")
        self.client_code = os.getenv("ANGEL_CLIENT_CODE", "AACA154788")
        self.password = os.getenv("ANGEL_PASSWORD", "0671")
        self.totp_secret = os.getenv("ANGEL_TOTP_SECRET", "BQTTOLITAFLL7LLPVMKXRZ7YIE")
        self.base_url = os.getenv("ANGEL_BASE_URL", "https://apiconnect.angelone.in")
        self.session_file = os.path.join("data", ".angel_session.json")
        self.master_file = os.path.join(".freebuff", "angel_master.json")

        self.session: Dict[str, Any] = {}
        self.symbol_to_token: Dict[str, str] = {}
        self.symbol_to_token_bse: Dict[str, str] = {}
        self.token_to_symbol: Dict[str, str] = {}
        self.profile: Dict[str, Any] = {}
        self.funds: Dict[str, Any] = {}
        self.last_auth_time = 0
        self._quote_cache: Dict[str, Dict[str, Any]] = {}
        self._quote_cache_ts: Dict[str, float] = {}
        self._http = requests.Session()

        self._load_master_tokens()
        self._load_cached_session()
        self._initialized = True

    def _load_master_tokens(self):
        """Loads token mapping from .freebuff/angel_master.json (auto-refreshing if >24h old)."""
        try:
            need_refresh = (not os.path.exists(self.master_file)) or ((time.time() - os.path.getmtime(self.master_file)) > 86400)
            if need_refresh:
                url = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
                r = requests.get(url, timeout=25)
                if r.status_code == 200 and len(r.content) > 5_000_000:
                    os.makedirs(os.path.dirname(self.master_file), exist_ok=True)
                    with open(self.master_file, "wb") as wf:
                        wf.write(r.content)
                    print(f"[AngelEngine] Refreshed angel_master.json ({len(r.content)} bytes).")
        except Exception as exc:
            print(f"[AngelEngine] Master refresh warning: {exc}")
        if os.path.exists(self.master_file):
            try:
                t0 = time.time()
                with open(self.master_file, "r", encoding="utf-8") as f:
                    master = json.load(f)
                count = 0
                # Every NSE series, not only -EQ. Stocks on the BE (trade-to-trade), SM (SME)
                # and ST series (BI-BE, SHALPAINTS-BE, TAC-ST, TECHD-SM) had no token here,
                # so live quotes never reached them and their price came from a delayed
                # fallback that could be minutes old. EQ wins when a symbol has both.
                nse_syms = []
                for item in master:
                    seg = item.get("exch_seg")
                    sym = item.get("symbol", "").strip()
                    tok = str(item.get("token", "")).strip()
                    if not tok:
                        continue
                    if seg == "NSE" and "-" in sym:
                        nse_syms.append((sym, tok))
                    elif seg == "BSE" and sym and "-" not in sym:
                        self.symbol_to_token_bse.setdefault(sym, tok)
                for want_eq in (True, False):
                    for sym, tok in nse_syms:
                        base_sym, series = sym.rsplit("-", 1)
                        if (series == "EQ") != want_eq:
                            continue
                        if base_sym in self.symbol_to_token:
                            continue
                        self.symbol_to_token[base_sym] = tok
                        self.token_to_symbol[tok] = base_sym
                        count += 1
                print(f"[AngelEngine] Loaded {count} NSE tokens in {round(time.time() - t0, 2)}s.")
            except Exception as e:
                print(f"[AngelEngine] Error loading master tokens: {e}")

    def _load_cached_session(self):
        """Loads cached session from data/.angel_session.json if valid."""
        if os.path.exists(self.session_file):
            try:
                with open(self.session_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    sess = data.get("session", {})
                    if sess.get("jwtToken"):
                        self.session = sess
                        self.last_auth_time = data.get("sessionAt", 0) / 1000
                        print(f"[AngelEngine] Loaded cached session for {self.client_code}.")
            except Exception as e:
                print(f"[AngelEngine] Error loading cached session: {e}")

    def _get_headers(self) -> Dict[str, str]:
        """Builds standard Angel One SmartAPI request headers."""
        jwt_token = self.session.get("jwtToken", "")
        return {
            "Authorization": f"Bearer {jwt_token}" if jwt_token else "",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-UserType": "USER",
            "X-SourceID": "WEB",
            "X-ClientLocalIP": "127.0.0.1",
            "X-ClientPublicIP": "127.0.0.1",
            "X-MACAddress": "00:00:00:00:00:00",
            "X-PrivateKey": self.api_key,
        }

    def authenticate(self, force: bool = False) -> bool:
        """Authenticates with Angel One using TOTP and stores the session."""
        now = time.time()
        # If authenticated within last 6 hours and not forced, return True
        if not force and self.session.get("jwtToken") and (now - self.last_auth_time < 21600):
            return True

        if not self.totp_secret or not self.client_code or not self.password:
            print("[AngelEngine] Missing credentials for authentication.")
            return False

        try:
            totp = pyotp.TOTP(self.totp_secret).now()
            headers = {
                "Content-Type": "application/json",
                "Accept": "application/json",
                "X-UserType": "USER",
                "X-SourceID": "WEB",
                "X-ClientLocalIP": "127.0.0.1",
                "X-ClientPublicIP": "127.0.0.1",
                "X-MACAddress": "00:00:00:00:00:00",
                "X-PrivateKey": self.api_key,
            }
            payload = {
                "clientcode": self.client_code,
                "password": self.password,
                "totp": totp
            }
            url = f"{self.base_url}/rest/auth/angelbroking/user/v1/loginByPassword"
            r = requests.post(url, json=payload, headers=headers, timeout=10)
            res = r.json()
            if res.get("status") is True:
                data = res.get("data", {})
                self.session = {
                    "jwtToken": data.get("jwtToken"),
                    "refreshToken": data.get("refreshToken"),
                    "feedToken": data.get("feedToken"),
                    "apiKey": self.api_key,
                    "clientCode": self.client_code
                }
                self.last_auth_time = now
                session_data = {
                    "session": self.session,
                    "sessionAt": int(now * 1000)
                }
                os.makedirs(os.path.dirname(self.session_file), exist_ok=True)
                with open(self.session_file, "w", encoding="utf-8") as f:
                    json.dump(session_data, f, indent=2)
                print(f"[AngelEngine] Login successful for {self.client_code}.")
                return True
            else:
                print(f"[AngelEngine] Login failed: {res.get('message')}")
                return False
        except Exception as e:
            print(f"[AngelEngine] Exception during login: {e}")
            return False

    def is_connected(self) -> bool:
        """Returns True if valid session exists."""
        return bool(self.session.get("jwtToken"))

    def get_profile(self) -> Dict[str, Any]:
        """Fetches user profile from Angel One."""
        if not self.is_connected():
            if not self.authenticate():
                return {"success": False, "message": "Not authenticated"}

        url = f"{self.base_url}/rest/secure/angelbroking/user/v1/getProfile"
        try:
            r = requests.get(url, headers=self._get_headers(), timeout=10)
            res = r.json()
            if res.get("status") is True:
                self.profile = res.get("data", {})
                return {"success": True, "profile": self.profile}
            elif res.get("errorcode") in ["AG8001", "AG8002", "AG8003"]:  # Token expired
                if self.authenticate(force=True):
                    r = requests.get(url, headers=self._get_headers(), timeout=10)
                    res = r.json()
                    self.profile = res.get("data", {})
                    return {"success": True, "profile": self.profile}
            return {"success": False, "message": res.get("message", "Profile fetch failed")}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def get_rms_funds(self) -> Dict[str, Any]:
        """Fetches RMS funds & margin details from Angel One."""
        if not self.is_connected():
            if not self.authenticate():
                return {"success": False, "message": "Not authenticated"}

        url = f"{self.base_url}/rest/secure/angelbroking/user/v1/getRMS"
        try:
            r = self._http.get(url, headers=self._get_headers(), timeout=5)
            res = r.json()
            if res.get("status") is True:
                self.funds = res.get("data", {})
                return {"success": True, "funds": self.funds}
            elif res.get("errorcode") in ["AG8001", "AG8002", "AG8003"]:
                if self.authenticate(force=True):
                    r = self._http.get(url, headers=self._get_headers(), timeout=5)
                    res = r.json()
                    self.funds = res.get("data", {})
                    return {"success": True, "funds": self.funds}
            return {"success": False, "message": res.get("message", "RMS funds fetch failed")}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def get_holdings(self) -> Dict[str, Any]:
        """Fetches all equity holdings from Angel One."""
        if not self.is_connected():
            if not self.authenticate():
                return {"success": False, "message": "Not authenticated"}

        url = f"{self.base_url}/rest/secure/angelbroking/portfolio/v1/getAllHolding"
        try:
            r = self._http.get(url, headers=self._get_headers(), timeout=5)
            res = r.json()
            if res.get("status") is True:
                return {"success": True, "holdings": res.get("data", {}).get("holdings", [])}
            elif res.get("errorcode") in ["AG8001", "AG8002", "AG8003"]:
                if self.authenticate(force=True):
                    r = self._http.get(url, headers=self._get_headers(), timeout=5)
                    res = r.json()
                    if res.get("status") is True:
                        return {"success": True, "holdings": res.get("data", {}).get("holdings", [])}
            return {"success": False, "message": res.get("message")}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def get_positions(self) -> Dict[str, Any]:
        """Fetches open positions from Angel One."""
        if not self.is_connected():
            if not self.authenticate():
                return {"success": False, "message": "Not authenticated"}

        url = f"{self.base_url}/rest/secure/angelbroking/order/v1/getPosition"
        try:
            r = self._http.get(url, headers=self._get_headers(), timeout=5)
            res = r.json()
            if res.get("status") is True:
                return {"success": True, "positions": res.get("data") or []}
            elif res.get("errorcode") in ["AG8001", "AG8002", "AG8003"]:
                if self.authenticate(force=True):
                    r = self._http.get(url, headers=self._get_headers(), timeout=5)
                    res = r.json()
                    if res.get("status") is True:
                        return {"success": True, "positions": res.get("data") or []}
            return {"success": False, "message": res.get("message")}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def get_order_book(self) -> Dict[str, Any]:
        """Fetches order book from Angel One."""
        if not self.is_connected():
            if not self.authenticate():
                return {"success": False, "orders": []}

        url = f"{self.base_url}/rest/secure/angelbroking/order/v1/getOrderBook"
        try:
            r = self._http.get(url, headers=self._get_headers(), timeout=5)
            res = r.json()
            if res.get("status") is True:
                return {"success": True, "orders": res.get("data") or []}
            elif res.get("errorcode") in ["AG8001", "AG8002", "AG8003"]:
                if self.authenticate(force=True):
                    r = self._http.get(url, headers=self._get_headers(), timeout=5)
                    res = r.json()
                    if res.get("status") is True:
                        return {"success": True, "orders": res.get("data") or []}
            return {"success": False, "orders": [], "message": res.get("message")}
        except Exception as e:
            return {"success": False, "orders": [], "error": str(e)}

    def get_quotes(self, symbols: List[str], max_age_seconds: float = 15.0) -> Dict[str, Dict[str, Any]]:
        """
        Fetches live market quotes for a list of equity symbols from Angel One.
        Uses in-memory TTL caching and batches up to 50 tokens per API call with rate limiting.
        """
        if not symbols:
            return {}

        now = time.time()
        # Short backoff after a network error: serve stale cached quotes instead of
        # hammering Angel one call per loop, and never block candle data for it.
        if now < getattr(self, "_quote_backoff_until", 0.0):
            out = {}
            for s in symbols:
                clean_s = s.strip().upper().replace("-EQ", "")
                if clean_s in getattr(self, "_quote_cache", {}):
                    out[clean_s] = self._quote_cache[clean_s]
            return out
        results: Dict[str, Dict[str, Any]] = {}
        missing_syms: List[str] = []

        # 1. Return fresh quotes from cache if within TTL
        for s in symbols:
            clean_s = s.strip().upper().replace("-EQ", "")
            if clean_s in getattr(self, "_quote_cache", {}) and (now - self._quote_cache_ts.get(clean_s, 0) < max_age_seconds):
                results[clean_s] = self._quote_cache[clean_s]
            else:
                missing_syms.append(clean_s)

        if not missing_syms:
            return results

        if not self.is_connected():
            if not self.authenticate():
                # Fallback to existing cached quotes even if stale
                for s in missing_syms:
                    if s in getattr(self, "_quote_cache", {}):
                        results[s] = self._quote_cache[s]
                return results

        token_to_sym = {}
        for clean_s in missing_syms:
            tok = self.symbol_to_token.get(clean_s) or INDEX_TOKENS.get(clean_s)
            if tok:
                token_to_sym.setdefault(tok, clean_s)

        if not token_to_sym and not self.symbol_to_token_bse:
            return results

        chunk_size = 50
        url = f"{self.base_url}/rest/secure/angelbroking/market/v1/quote/"

        # Small lock/rate limiter for get_quotes so 21 chunks don't trip HTTP 403 (1 req/sec limit)
        if not hasattr(self, "_quote_lock"):
            self._quote_lock = threading.Lock()
            self._quote_last_ts = 0.0
            self._quote_pause_until = 0.0
            self._quote_403_count = 0

        if time.time() < self._quote_pause_until:
            return results

        def _fetch_exchange(exch: str, tmap: Dict[str, str]) -> None:
          tokens = list(tmap.keys())
          for i in range(0, len(tokens), chunk_size):
            if time.time() < self._quote_pause_until:
                return
            chunk = tokens[i:i + chunk_size]
            payload = {
                "mode": "FULL",
                "exchangeTokens": {
                    exch: chunk
                }
            }
            try:
                # Strictly space quote requests >= 1.05s apart to prevent Angel One HTTP 403 rate blocks
                with self._quote_lock:
                    gap = 1.05 - (time.time() - self._quote_last_ts)
                    if gap > 0:
                        time.sleep(gap)
                    self._quote_last_ts = time.time()
                r = self._http.post(url, json=payload, headers=self._get_headers(), timeout=5)
                if r.status_code == 403:
                    self._quote_403_count += 1
                    self._quote_pause_until = time.time() + 15.0
                    print(f"[AngelEngine] quote HTTP 403 (#{self._quote_403_count}) — pausing quotes 15s to clear rate block")
                    return
                res = r.json() if (r.status_code == 200 and r.text) else {}
                if res.get("errorcode") in ["AG8001", "AG8002", "AG8003"]:
                    if self.authenticate(force=True):
                        r = self._http.post(url, json=payload, headers=self._get_headers(), timeout=5)
                        res = r.json() if (r.status_code == 200 and r.text) else {}

                if res.get("status") is True:
                    fetched = res.get("data", {}).get("fetched", [])
                    for q in fetched:
                        tok = str(q.get("symbolToken", ""))
                        sym = tmap.get(tok)
                        if not sym:
                            sym = str(q.get("tradingSymbol", "")).split("-")[0]
                        
                        ltp = float(q.get("ltp") or 0.0)
                        close = float(q.get("close") or 0.0)
                        open_p = float(q.get("open") or 0.0)
                        high_p = float(q.get("high") or 0.0)
                        low_p = float(q.get("low") or 0.0)
                        vwap_p = float(q.get("avgPrice") or 0.0)
                        vol = int(q.get("tradeVolume") or 0)
                        chg = round(ltp - close, 2) if (ltp and close) else 0.0
                        pct = round((chg / close * 100.0), 2) if close > 0 else 0.0

                        quote_item = {
                            "symbol": sym,
                            "token": tok,
                            "ltp": ltp,
                            "open": open_p,
                            "high": high_p,
                            "low": low_p,
                            "close": close,
                            "vwap": vwap_p,
                            "change": chg,
                            "changePercent": pct,
                            "volume": vol,
                            "exchange": exch,
                            "source": "angelone",
                            "broker": "angelone"
                        }
                        results[sym] = quote_item
                        self._quote_cache[sym] = quote_item
                        self._quote_cache_ts[sym] = now
            except Exception as e:
                print(f"[AngelEngine] Error fetching quote chunk {i}: {e}")
                self._quote_backoff_until = time.time() + 3.0
                return

        _fetch_exchange("NSE", token_to_sym)
        # BE and ST series names (SHALPAINTS-BE, BI-BE, TAC-ST) are refused on the NSE quote
        # call, so their rows had no live price at all. The BSE token quotes the same stock.
        bse_map: Dict[str, str] = {}
        for s in [x for x in missing_syms if x not in results]:
            tok = self.symbol_to_token_bse.get(s)
            if tok:
                bse_map.setdefault(tok, s)
        if bse_map:
            _fetch_exchange("BSE", bse_map)

        # For any symbols that failed network fetch, supply last cached value if available
        for s in missing_syms:
            if s not in results and s in getattr(self, "_quote_cache", {}):
                results[s] = self._quote_cache[s]

        return results

    def get_top_gainers_losers(self) -> Dict[str, List[Dict[str, Any]]]:
        """Fetches official Top Gainers and Losers directly from Angel One API and resolves cash equity quotes."""
        if not self.is_connected():
            if not self.authenticate():
                return {"gainers": [], "losers": []}
        url = f"{self.base_url}/rest/secure/angelbroking/marketData/v1/gainersLosers"
        raw_gainers, raw_losers = [], []
        try:
            r_g = requests.post(url, json={"datatype": "PercPriceGainers", "expirytype": "NEAR"}, headers=self._get_headers(), timeout=6)
            if r_g.status_code == 200:
                raw_gainers = r_g.json().get("data", []) or []
            time.sleep(1.0)
            r_l = requests.post(url, json={"datatype": "PercPriceLosers", "expirytype": "NEAR"}, headers=self._get_headers(), timeout=6)
            if r_l.status_code == 200:
                raw_losers = r_l.json().get("data", []) or []
        except Exception as e:
            print(f"[AngelEngine] gainersLosers error: {e}")

        def extract_sym(ts: str) -> str:
            return re.sub(r'\d{2}[A-Z]{3}\d{2}FUT$', '', str(ts or '')).strip()

        all_syms = []
        for x in raw_gainers + raw_losers:
            ts = x.get("tradingSymbol") or ""
            sym = extract_sym(ts)
            if sym and sym not in all_syms:
                all_syms.append(sym)

        quotes = self.get_quotes(all_syms) if all_syms else {}

        def build_item(raw_item: Dict[str, Any]) -> Dict[str, Any]:
            ts = raw_item.get("tradingSymbol") or ""
            sym = extract_sym(ts)
            q = quotes.get(sym, {})
            ltp = float(q.get("ltp") or raw_item.get("ltp") or 0.0)
            chg = float(q.get("change") or raw_item.get("netChange") or 0.0)
            pct = float(q.get("changePercent") or raw_item.get("percentChange") or 0.0)
            vol = int(q.get("volume") or 0)
            return {
                "symbol": sym,
                "name": sym,
                "price": ltp,
                "lastPrice": ltp,
                "currentPrice": ltp,
                "change": chg,
                "pChange": pct,
                "changePercent": pct,
                "volume": vol,
                "source": "angelone",
                "broker": "angelone"
            }

        g_list = [build_item(x) for x in raw_gainers if x.get("tradingSymbol")]
        l_list = [build_item(x) for x in raw_losers if x.get("tradingSymbol")]
        g_list = sorted([x for x in g_list if x["symbol"]], key=lambda x: x["changePercent"], reverse=True)
        l_list = sorted([x for x in l_list if x["symbol"]], key=lambda x: x["changePercent"])

        if g_list or l_list:
            self._cached_top_movers = {"gainers": g_list, "losers": l_list}
            return self._cached_top_movers
        elif getattr(self, "_cached_top_movers", None):
            return self._cached_top_movers

        return {"gainers": [], "losers": []}

    def get_historical_candles(
        self,
        symbol: str,
        from_date: str,
        to_date: str,
        interval: str = "ONE_DAY"
    ) -> List[Dict[str, Any]]:
        """
        Fetches historical OHLCV candles from Angel One for a given stock.
        from_date and to_date format: 'YYYY-MM-DD HH:MM' or 'YYYY-MM-DD'
        interval options: ONE_MINUTE, THREE_MINUTE, FIVE_MINUTE, TEN_MINUTE,
                          FIFTEEN_MINUTE, THIRTY_MINUTE, ONE_HOUR, ONE_DAY
        """
        if not self.is_connected():
            if not self.authenticate():
                return []

        clean_sym = symbol.strip().upper().replace("-EQ", "")
        token = INDEX_TOKENS.get(clean_sym) or self.symbol_to_token.get(clean_sym)
        if not token:
            print(f"[AngelEngine] No token found for symbol {clean_sym}")
            return []

        exchange = "BSE" if "SENSEX" in clean_sym else "NSE"

        inter_map = {
            "1d": "ONE_DAY", "day": "ONE_DAY", "daily": "ONE_DAY", "one_day": "ONE_DAY", "d": "ONE_DAY",
            "15m": "FIFTEEN_MINUTE", "15min": "FIFTEEN_MINUTE", "15minute": "FIFTEEN_MINUTE",
            "5m": "FIVE_MINUTE", "5min": "FIVE_MINUTE", "5minute": "FIVE_MINUTE",
            "3m": "THREE_MINUTE", "3min": "THREE_MINUTE", "3minute": "THREE_MINUTE",
            "1m": "ONE_MINUTE", "1min": "ONE_MINUTE", "1minute": "ONE_MINUTE",
            "10m": "TEN_MINUTE", "10min": "TEN_MINUTE", "10minute": "TEN_MINUTE",
            "30m": "THIRTY_MINUTE", "30min": "THIRTY_MINUTE", "30minute": "THIRTY_MINUTE",
            "60m": "ONE_HOUR", "60min": "ONE_HOUR", "1h": "ONE_HOUR", "1hour": "ONE_HOUR",
            "60minute": "ONE_HOUR"
        }
        actual_interval = inter_map.get(str(interval).lower(), str(interval).upper())

        # Standardize date format: 'YYYY-MM-DD HH:MM'
        if len(from_date) == 10:
            from_date = f"{from_date} 09:15"
        if len(to_date) == 10:
            to_date = f"{to_date} 15:30"

        url = f"{self.base_url}/rest/secure/angelbroking/historical/v1/getCandleData"
        payload = {
            "exchange": exchange,
            "symboltoken": token,
            "interval": actual_interval,
            "fromdate": from_date,
            "todate": to_date
        }

        if time.time() < getattr(self, "_api_cooldown_until", 0.0):
            return []

        # Angel's historical endpoint answers a burst with a plain-text 403
        # ("Access denied because of exceeding access rate"). The chart fires
        # several candle requests at once - initial load, three MTF timeframes,
        # infinite scroll - so calls are queued behind one lock with a minimum
        # gap, retried, and briefly cached. Without this every page silently
        # falls back to the stored bhavcopy panel.
        lock = getattr(self, "_candle_lock", None)
        if lock is None:
            lock = self._candle_lock = threading.Lock()
        cache = getattr(self, "_candle_cache", None)
        if cache is None:
            cache = self._candle_cache = {}
        cache_key = (clean_sym, actual_interval, from_date, to_date)
        ttl = 120.0 if actual_interval in ("ONE_DAY", "ONE_WEEK", "ONE_MONTH") else 8.0
        def _rows(res):
            return [{"date": c[0], "open": float(c[1]), "high": float(c[2]),
                     "low": float(c[3]), "close": float(c[4]),
                     "volume": int(c[5])}
                    for c in (res.get("data") or [])]

        def _fetch():
            """One paced, retried candle request. Returns None when it fails.

            Angel allows about one historical request per 3.4 s (measured: 14 of 40 at 1.2 s
            spacing). A 1.0 s gap made every other call a 403 "Access denied because of
            exceeding access rate". A 2.0 s timeout also cut off 6-day 1m responses, which
            take 1.6-3 s. Gap is 3.35 s, timeout 8 s, a timeout is retried once, and a 403
            rate-limit stops for 30 s instead of hammering the block open again.
            """
            for attempt in range(2):
                with lock:
                    # a request that queued behind another for this key reuses
                    # that response instead of calling the API again
                    queued = cache.get(cache_key)
                    if queued and queued[1] and (time.time() - queued[0]) < ttl:
                        return queued[1]
                    gap = 3.35 - (time.time() - getattr(self, "_candle_last_call", 0.0))
                    if gap > 0:
                        time.sleep(gap)
                    self._candle_last_call = time.time()
                try:
                    r = requests.post(url, json=payload, headers=self._get_headers(), timeout=8.0)
                except Exception as e:
                    print(f"[AngelEngine] Exception fetching candles for {clean_sym}: {e}")
                    time.sleep(0.6 * (attempt + 1))
                    continue
                body = r.text or ""
                if r.status_code != 200:
                    print(f"[AngelEngine] candle HTTP {r.status_code} for {clean_sym} {actual_interval}: {body[:160]!r}")
                if r.status_code == 403 and "rate" in body.lower():
                    self._candle_backoff_until = time.time() + 30.0
                    break
                if r.status_code != 200:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                try:
                    res = r.json()
                except Exception:
                    time.sleep(0.4 * (attempt + 1))
                    continue
                if res.get("status") is True:
                    candles = _rows(res)
                    with lock:
                        cache[cache_key] = (time.time(), candles)
                        if len(cache) > 400:
                            for stale in list(cache)[:100]:
                                cache.pop(stale, None)
                    return candles
                msg = str(res.get("message", ""))
                if res.get("errorcode") in ["AG8001", "AG8002", "AG8003"] or "Invalid Token" in msg or "Token Expired" in msg:
                    if self.authenticate(force=True):
                        continue
                print(f"[AngelEngine] Candle fetch error for {clean_sym}: {msg}")
                return None
            print(f"[AngelEngine] Candle fetch for {clean_sym} {actual_interval} failed or rate-limited")
            # Pause the endpoint for a while so callers get cached/fallback data instantly
            # instead of queueing behind doomed requests. Keep a longer pause after a 403 so
            # the broker's access-rate block can clear.
            self._candle_backoff_until = max(getattr(self, "_candle_backoff_until", 0.0), time.time() + 8.0)
            return None

        # stale-while-revalidate: a chart must open instantly, so an existing
        # series is served even when it has aged past its TTL and refreshed in
        # the background. Only a genuinely cold key waits for the network.
        with lock:
            hit = cache.get(cache_key)
            stale = hit[1] if (hit and hit[1]) else None
            age = (time.time() - hit[0]) if stale else None
            refresh_ts = getattr(self, "_candle_refresh_ts", None)
            if refresh_ts is None:
                refresh_ts = self._candle_refresh_ts = {}
        backoff = getattr(self, "_candle_backoff_until", 0.0)
        if stale is not None:
            if (age is not None and age >= ttl and time.time() >= backoff
                    and (time.time() - refresh_ts.get(cache_key, 0.0)) > 5.0):
                refresh_ts[cache_key] = time.time()
                threading.Thread(target=_fetch, daemon=True).start()
            return [dict(c) for c in stale]

        if time.time() < backoff:
            return []

        candles = _fetch()
        if candles:
            return [dict(c) for c in candles]
        # last resort: another cached range for the same symbol and interval,
        # so a rate-limited minute still shows a real series to scroll
        with lock:
            for (cs_sym, cs_iv, _f, _t), (_ts, cs_rows) in cache.items():
                if cs_sym == clean_sym and cs_iv == actual_interval and cs_rows:
                    return [dict(c) for c in cs_rows]
        return []

    def get_status(self) -> Dict[str, Any]:
        """Returns comprehensive broker status for API endpoints."""
        connected = self.is_connected()
        return {
            "connected": connected,
            "broker": "angelone",
            "clientCode": self.client_code,
            "clientName": self.profile.get("name", "BALTHI GOWTHAM") if connected else None,
            "hasCredentials": True,
            "status": "ACTIVE" if connected else "DISCONNECTED",
            "feedAvailable": connected and bool(self.session.get("feedToken")),
            "authType": "TOTP_SMARTAPI",
            "lastAuthTime": self.last_auth_time,
            "exchanges": self.profile.get("exchanges", ["nse_cm", "nse_fo", "bse_cm", "mcx_fo"]),
            "products": self.profile.get("products", ["CNC", "MIS", "NRML", "MARGIN"]),
            "tokenUniverseCount": len(self.symbol_to_token)
        }

angel_engine = AngelEngine()
