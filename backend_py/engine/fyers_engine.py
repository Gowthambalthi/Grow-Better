# backend_py/engine/fyers_engine.py
"""
Fyers API v3 Integration Engine for OpenAlgo
Handles OAuth2 auth-code login, daily session persistence, historical 1m/5m/15m/1D candles,
and live quotes using Fyers REST API v3.
"""

import datetime
import hashlib
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, quote, urlparse

import requests

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
SESSION_PATH = ROOT_DIR / "data" / "fyers_session.json"

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT_DIR / ".env")
except Exception:
    pass


def _today_ist_str() -> str:
    utc_now = datetime.datetime.now(datetime.timezone.utc)
    ist_now = utc_now + datetime.timedelta(hours=5, minutes=30)
    return ist_now.strftime("%Y-%m-%d")


class FyersEngine:
    AUTH_BASE = "https://api-t1.fyers.in/api/v3"
    DATA_BASE = "https://api-t1.fyers.in/data"

    def __init__(self) -> None:
        self.app_id: str = os.getenv("FYERS_APP_ID", "").strip()
        self.secret_id: str = os.getenv("FYERS_SECRET_ID", "").strip()
        self.redirect_uri: str = os.getenv(
            "FYERS_REDIRECT_URI", "http://127.0.0.1:4000/fyers/callback"
        ).strip()
        self.enabled: bool = os.getenv("FYERS_ENABLED", "true").strip().lower() in ("1", "true", "yes")
        self.access_token: Optional[str] = None
        self.session_date: Optional[str] = None
        self.profile: Dict[str, Any] = {}
        self._lock = threading.Lock()
        self._last_hist_call: float = 0.0
        self._hist_backoff_until: float = 0.0
        self._hist_cache: Dict[Any, Any] = {}
        self._load_session()

    def _refresh_env(self) -> None:
        if not self.app_id:
            self.app_id = os.getenv("FYERS_APP_ID", "").strip()
        if not self.secret_id:
            self.secret_id = os.getenv("FYERS_SECRET_ID", "").strip()
        if not self.redirect_uri:
            self.redirect_uri = os.getenv(
                "FYERS_REDIRECT_URI", "http://127.0.0.1:4000/fyers/callback"
            ).strip()

    def _load_session(self) -> None:
        try:
            if not SESSION_PATH.exists():
                return
            data = json.loads(SESSION_PATH.read_text(encoding="utf-8"))
            if data.get("date") == _today_ist_str() and data.get("access_token"):
                self.access_token = str(data["access_token"])
                self.session_date = str(data["date"])
                self.profile = data.get("profile") or {}
                print("[FyersEngine] Loaded cached Fyers session for today.")
        except Exception as exc:
            print(f"[FyersEngine] Failed to load session: {exc}")

    def _save_session(self) -> None:
        try:
            SESSION_PATH.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "date": self.session_date or _today_ist_str(),
                "access_token": self.access_token,
                "profile": self.profile,
                "updated_at": datetime.datetime.now().isoformat(),
            }
            SESSION_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except Exception as exc:
            print(f"[FyersEngine] Failed to save session: {exc}")

    def is_connected(self) -> bool:
        if not self.enabled or not self.access_token:
            return False
        if self.session_date and self.session_date != _today_ist_str():
            return False
        return True

    def get_login_url(self, redirect_uri: Optional[str] = None) -> str:
        self._refresh_env()
        redir = (redirect_uri or self.redirect_uri).strip()
        return (
            f"{self.AUTH_BASE}/generate-authcode"
            f"?client_id={quote(self.app_id, safe='')}"
            f"&redirect_uri={quote(redir, safe='')}"
            f"&response_type=code"
            f"&state=openalgo"
        )

    @staticmethod
    def _extract_auth_code(auth_code_or_url: str) -> str:
        raw = str(auth_code_or_url or "").strip()
        if "auth_code=" in raw:
            parsed = urlparse(raw)
            qs = parse_qs(parsed.query)
            if "auth_code" in qs and qs["auth_code"]:
                return qs["auth_code"][0].strip()
        return raw

    def _auth_header(self) -> Dict[str, str]:
        return {"Authorization": f"{self.app_id}:{self.access_token}"}

    def exchange_auth_code(self, auth_code_or_url: str) -> Dict[str, Any]:
        self._refresh_env()
        code = self._extract_auth_code(auth_code_or_url)
        if not code:
            return {"success": False, "error": "Missing auth_code"}
        if not self.app_id or not self.secret_id:
            return {"success": False, "error": "Missing FYERS_APP_ID or FYERS_SECRET_ID"}

        app_hash = hashlib.sha256(f"{self.app_id}:{self.secret_id}".encode("utf-8")).hexdigest()
        try:
            resp = requests.post(
                f"{self.AUTH_BASE}/validate-authcode",
                json={
                    "grant_type": "authorization_code",
                    "appIdHash": app_hash,
                    "code": code,
                },
                timeout=10.0,
            )
            data = resp.json()
        except Exception as exc:
            return {"success": False, "error": f"Token exchange failed: {exc}"}

        if data.get("s") == "ok" and data.get("access_token"):
            self.access_token = str(data["access_token"])
            self.session_date = _today_ist_str()
            self.profile = self.get_profile() or {}
            self._save_session()
            print("[FyersEngine] Connected successfully to Fyers API v3.")
            return {"success": True, "profile": self.profile}

        return {"success": False, "error": data.get("message") or str(data)}

    def get_profile(self) -> Optional[Dict[str, Any]]:
        if not self.access_token:
            return None
        try:
            resp = requests.get(
                f"{self.AUTH_BASE}/profile",
                headers=self._auth_header(),
                timeout=6.0,
            )
            data = resp.json()
            if data.get("s") == "ok":
                return data.get("data") or {}
        except Exception:
            pass
        return None

    @staticmethod
    def _to_fyers_symbol(symbol: str) -> str:
        clean = str(symbol or "").strip().upper()
        if clean.startswith("NSE:") or clean.startswith("BSE:"):
            return clean
        if clean.endswith(".NS"):
            clean = clean[:-3]
        if clean in ("NIFTY", "NIFTY50", "NIFTY 50"):
            return "NSE:NIFTY50-INDEX"
        if clean in ("BANKNIFTY", "NIFTY BANK"):
            return "NSE:NIFTYBANK-INDEX"
        return f"NSE:{clean}-EQ"

    @staticmethod
    def _to_fyers_resolution(interval: str) -> str:
        iv = str(interval or "1m").strip().lower()
        mapping = {
            "1m": "1",
            "one_minute": "1",
            "3m": "3",
            "5m": "5",
            "five_minute": "5",
            "15m": "15",
            "fifteen_minute": "15",
            "30m": "30",
            "60m": "60",
            "1h": "60",
            "1d": "D",
            "d": "D",
            "one_day": "D",
        }
        return mapping.get(iv, "1")

    def get_historical_candles(
        self,
        symbol: str,
        from_date: str,
        to_date: str,
        interval: str = "1m",
    ) -> List[Dict[str, Any]]:
        if not self.is_connected():
            return []
        if time.time() < self._hist_backoff_until:
            return []

        f_sym = self._to_fyers_symbol(symbol)
        res = self._to_fyers_resolution(interval)
        d_from = str(from_date)[:10]
        d_to = str(to_date)[:10]
        ckey = (f_sym, res, d_from, d_to)
        ttl = 120.0 if res == "D" else 8.0

        with self._lock:
            hit = self._hist_cache.get(ckey)
            if hit and (time.time() - hit[0]) < ttl:
                return [dict(x) for x in hit[1]]
            gap = 0.14 - (time.time() - self._last_hist_call)
            if gap > 0:
                time.sleep(gap)
            self._last_hist_call = time.time()

        try:
            resp = requests.get(
                f"{self.DATA_BASE}/history",
                headers=self._auth_header(),
                params={
                    "symbol": f_sym,
                    "resolution": res,
                    "date_format": "1",
                    "range_from": d_from,
                    "range_to": d_to,
                    "cont_flag": "1",
                },
                timeout=8.0,
            )
            if resp.status_code == 429:
                self._hist_backoff_until = time.time() + 15.0
                return []
            if resp.status_code == 401:
                self.access_token = None
                return []
            data = resp.json()
            if data.get("s") != "ok":
                return []
            ist_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
            out: List[Dict[str, Any]] = []
            for row in data.get("candles") or []:
                if not isinstance(row, list) or len(row) < 6:
                    continue
                dt_ist = datetime.datetime.fromtimestamp(int(row[0]), tz=ist_tz)
                out.append({
                    "date": dt_ist.isoformat(),
                    "open": float(row[1]),
                    "high": float(row[2]),
                    "low": float(row[3]),
                    "close": float(row[4]),
                    "volume": int(row[5]),
                })
            with self._lock:
                self._hist_cache[ckey] = (time.time(), out)
                if len(self._hist_cache) > 500:
                    for stale in list(self._hist_cache)[:150]:
                        self._hist_cache.pop(stale, None)
            return [dict(x) for x in out]
        except Exception as exc:
            print(f"[FyersEngine] History fetch error for {f_sym}: {exc}")
            return []

    def get_quotes(self, symbols: List[str]) -> Dict[str, Dict[str, Any]]:
        if not self.is_connected() or not symbols:
            return {}
        out: Dict[str, Dict[str, Any]] = {}
        for i in range(0, len(symbols), 50):
            batch = symbols[i : i + 50]
            f_syms = [self._to_fyers_symbol(s) for s in batch]
            try:
                resp = requests.get(
                    f"{self.DATA_BASE}/quotes",
                    headers=self._auth_header(),
                    params={"symbols": ",".join(f_syms)},
                    timeout=6.0,
                )
                data = resp.json()
                if data.get("s") == "ok":
                    for item in data.get("d") or []:
                        v = item.get("v") or {}
                        n = str(item.get("n") or "")
                        clean = n.replace("NSE:", "").replace("-EQ", "")
                        out[clean] = {
                            "ltp": float(v.get("lp") or 0.0),
                            "open": float(v.get("open_price") or 0.0),
                            "high": float(v.get("high_price") or 0.0),
                            "low": float(v.get("low_price") or 0.0),
                            "close": float(v.get("prev_close_price") or 0.0),
                            "volume": float(v.get("volume") or 0.0),
                        }
            except Exception:
                pass
        return out


fyers_engine = FyersEngine()
