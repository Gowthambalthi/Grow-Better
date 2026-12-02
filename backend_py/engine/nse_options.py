"""Real NSE option chain (nseindia.com), cached.

The FnO pages were built from a synthetic chain (`FnoEngine.generate_option_chain`)
with a smooth, mirrored OI profile and a fixed expiry. This module reads the
exchange's own option-chain-v3 JSON: strikes, last price, OI, OI change, IV,
volume and the underlying value. Everything derived from it (PCR, max pain,
walls, ATM straddle, expected range) is computed from those real fields.

If NSE cannot be reached the functions return None so callers can say the chain
is unavailable instead of inventing one.
"""

import datetime
import threading
import time
from typing import Any, Dict, List, Optional

import requests

BASE = "https://www.nseindia.com"
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/option-chain",
}
SYMBOLS = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50"}

_LOCK = threading.Lock()
_SESSION: Optional[requests.Session] = None
_CACHE: Dict[Any, Any] = {}


def _session() -> requests.Session:
    global _SESSION
    if _SESSION is None:
        s = requests.Session()
        s.headers.update(HEADERS)
        try:
            s.get(BASE + "/option-chain", timeout=12)
        except Exception:
            pass
        _SESSION = s
    return _SESSION


def _get(path: str, params: Optional[Dict[str, Any]] = None, ttl: int = 60):
    key = (path, tuple(sorted((params or {}).items())))
    now = time.time()
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
    s = _session()
    r = s.get(BASE + path, params=params, timeout=15)
    if r.status_code != 200:
        raise RuntimeError(f"NSE {path} -> HTTP {r.status_code}")
    data = r.json()
    with _LOCK:
        _CACHE[key] = (now, data)
    return data


def _iso(d: str) -> Optional[str]:
    try:
        return datetime.datetime.strptime(d.strip(), "%d-%b-%Y").strftime("%Y-%m-%d")
    except Exception:
        return None


def _fmt(iso: str) -> str:
    return datetime.datetime.strptime(iso, "%Y-%m-%d").strftime("%d-%b-%Y")


def expiries(symbol: str) -> List[str]:
    symbol = (symbol or "NIFTY").upper()
    if symbol not in SYMBOLS:
        return []
    today = datetime.date.today().strftime("%d-%b-%Y")
    try:
        raw = _get("/api/option-chain-v3",
                   {"type": "Indices", "symbol": symbol, "expiry": today}, ttl=300)
    except Exception:
        return []
    dates = (raw.get("records") or {}).get("expiryDates") or []
    out = [x for x in (_iso(d) for d in dates) if x]
    today_iso = datetime.date.today().isoformat()
    return [d for d in sorted(set(out)) if d >= today_iso]


def index_snapshot(names: List[str]) -> Dict[str, Dict[str, Any]]:
    """NSE index quotes: last, previous close, change, day high/low."""
    out: Dict[str, Dict[str, Any]] = {}
    try:
        raw = _get("/api/allIndices", ttl=45)
    except Exception:
        return out
    rows = raw.get("data") or []
    for row in rows:
        name = str(row.get("index") or row.get("indexSymbol") or "").upper()
        if name in names:
            out[name] = row
    return out


def _num(v) -> float:
    try:
        return float(v or 0)
    except Exception:
        return 0.0


def chain(symbol: str = "NIFTY", expiry: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Real option chain for one expiry, with derived stats. None if unavailable."""
    symbol = (symbol or "NIFTY").upper()
    if symbol not in SYMBOLS:
        return None
    exps = expiries(symbol)
    if not exps:
        return None
    exp = expiry if expiry in exps else exps[0]
    try:
        raw = _get("/api/option-chain-v3",
                   {"type": "Indices", "symbol": symbol, "expiry": _fmt(exp)}, ttl=45)
    except Exception:
        return None
    records = raw.get("records") or {}
    data = records.get("data") or []
    if not data:
        return None

    strikes: List[Dict[str, Any]] = []
    for row in data:
        k = row.get("strikePrice")
        if k is None:
            continue
        ce_raw = row.get("CE") or {}
        pe_raw = row.get("PE") or {}
        ce = {
            "ltp": _num(ce_raw.get("lastPrice")),
            "oi": int(_num(ce_raw.get("openInterest"))),
            "oiChange": int(_num(ce_raw.get("changeinOpenInterest"))),
            "iv": round(_num(ce_raw.get("impliedVolatility")), 2),
            "volume": int(_num(ce_raw.get("totalTradedVolume"))),
            "change": round(_num(ce_raw.get("change")), 2),
            "pChange": round(_num(ce_raw.get("pChange")), 2),
        } if ce_raw else None
        pe = {
            "ltp": _num(pe_raw.get("lastPrice")),
            "oi": int(_num(pe_raw.get("openInterest"))),
            "oiChange": int(_num(pe_raw.get("changeinOpenInterest"))),
            "iv": round(_num(pe_raw.get("impliedVolatility")), 2),
            "volume": int(_num(pe_raw.get("totalTradedVolume"))),
            "change": round(_num(pe_raw.get("change")), 2),
            "pChange": round(_num(pe_raw.get("pChange")), 2),
        } if pe_raw else None
        if not ce and not pe:
            continue
        strikes.append({"strike": k, "ce": ce, "pe": pe})
    strikes.sort(key=lambda s: s["strike"])
    if not strikes:
        return None

    spot = _num(records.get("underlyingValue")) or _num((data[0].get("CE") or {}).get("underlyingValue"))
    if spot <= 0:
        return None

    atm = min((s["strike"] for s in strikes), key=lambda k: abs(k - spot))
    atm_row = next(s for s in strikes if s["strike"] == atm)

    def total(key: str, side: str) -> int:
        return sum(int((s[side] or {}).get(key) or 0) for s in strikes)

    ce_oi, pe_oi = total("oi", "ce"), total("oi", "pe")
    pcr = round(pe_oi / ce_oi, 2) if ce_oi else None

    call_wall = max(strikes, key=lambda s: int((s["ce"] or {}).get("oi") or 0))
    put_wall = max(strikes, key=lambda s: int((s["pe"] or {}).get("oi") or 0))

    # max pain: strike where option buyers' total intrinsic payoff is smallest
    pain = {}
    for s in strikes:
        k = s["strike"]
        val = 0.0
        for row in strikes:
            ce = row["ce"] or {}
            pe = row["pe"] or {}
            val += int(ce.get("oi") or 0) * max(0.0, k - row["strike"])
            val += int(pe.get("oi") or 0) * max(0.0, row["strike"] - k)
        pain[k] = val
    max_pain = min(pain, key=pain.get) if pain else None

    ivs = [v for v in ((atm_row["ce"] or {}).get("iv"), (atm_row["pe"] or {}).get("iv")) if v]
    atm_iv = round(sum(ivs) / len(ivs), 2) if ivs else None
    straddle = round(_num((atm_row["ce"] or {}).get("ltp")) + _num((atm_row["pe"] or {}).get("ltp")), 2)
    dte = max(0, (datetime.date.fromisoformat(exp) - datetime.date.today()).days)

    return {
        "symbol": symbol,
        "expiry": exp,
        "expiries": exps,
        "spot": round(spot, 2),
        "atm": atm,
        "strikes": strikes,
        "pcr": pcr,
        "maxPain": max_pain,
        "atmIv": atm_iv,
        "straddle": straddle,
        "dte": dte,
        "walls": {
            "call": {"strike": call_wall["strike"],
                     "oi": int((call_wall["ce"] or {}).get("oi") or 0),
                     "chgDay": int((call_wall["ce"] or {}).get("oiChange") or 0)},
            "put": {"strike": put_wall["strike"],
                    "oi": int((put_wall["pe"] or {}).get("oi") or 0),
                    "chgDay": int((put_wall["pe"] or {}).get("oiChange") or 0)},
        },
        "timestamp": records.get("timestamp"),
    }
