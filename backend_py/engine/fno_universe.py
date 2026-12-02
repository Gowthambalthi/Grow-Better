"""Current NSE F&O (futures) underlyings.

The Smart Money board calls itself "F&O stocks", so it must use the exchange's
actual derivatives list rather than every liquid cash stock. Kite publishes the
full instrument master without auth; we keep the unique NFO futures underlyings
in `data/fno_underlyings.json` and refresh it weekly.
"""

import csv
import datetime
import io
import json
import os
import threading
from typing import Optional, Set

import requests

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CACHE_PATH = os.path.join(BASE_DIR, "data", "fno_underlyings.json")
SOURCE = "https://api.kite.trade/instruments"
INDICES = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50",
           "SENSEX", "BANKEX"}

_LOCK = threading.Lock()
_MEM: Optional[Set[str]] = None


def _read_cache() -> Optional[dict]:
    try:
        with open(CACHE_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def _fetch() -> Set[str]:
    r = requests.get(SOURCE, timeout=30)
    r.raise_for_status()
    reader = csv.DictReader(io.StringIO(r.text))
    out: Set[str] = set()
    for row in reader:
        if row.get("exchange") != "NFO":
            continue
        if row.get("instrument_type") != "FUT":
            continue
        name = (row.get("name") or "").strip().upper()
        if name:
            out.add(name)
    return out


def symbols() -> Set[str]:
    """F&O underlyings; refreshes weekly, falls back to the cached list."""
    global _MEM
    with _LOCK:
        if _MEM is not None:
            return _MEM
        cache = _read_cache()
        fresh = False
        if cache and cache.get("asOf"):
            try:
                asof = datetime.date.fromisoformat(cache["asOf"])
                fresh = (datetime.date.today() - asof).days < 7
            except Exception:
                fresh = False
        if fresh:
            _MEM = set(cache.get("symbols") or []) | INDICES
            return _MEM
        try:
            syms = _fetch()
            payload = {"asOf": datetime.date.today().isoformat(),
                       "source": SOURCE, "symbols": sorted(syms)}
            os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
            with open(CACHE_PATH, "w", encoding="utf-8") as fh:
                json.dump(payload, fh)
            _MEM = syms | INDICES
        except Exception:
            _MEM = (set((cache or {}).get("symbols") or []) | INDICES)
        return _MEM
