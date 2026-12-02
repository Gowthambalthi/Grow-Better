"""Live FII/DII data.

Sources (both real, no modelling):
  * Participant-wise open interest in equity derivatives: NSE daily archives CSV
    https://archives.nseindia.com/content/nsccl/fao_participant_oi_DDMMYYYY.csv
  * FII/FPI and DII cash-market activity: NSE's fiidiiTradeReact API for the latest
    session plus the historical series embedded in Moneycontrol's FII/DII page.

Data is cached in data/fii_dii/*.json so restarts do not re-download history.
"""

import csv
import datetime
import io
import json
import os
import re
import threading
import time
import urllib.request
from typing import Any, Dict, List, Optional

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA_DIR = os.path.join(BASE_DIR, "data", "fii_dii")
CASH_FILE = os.path.join(DATA_DIR, "cash_flows.json")
OI_FILE = os.path.join(DATA_DIR, "participant_oi.json")

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

PARTICIPANT_URL = "https://archives.nseindia.com/content/nsccl/fao_participant_oi_%s.csv"
NSE_CASH_URL = "https://www.nseindia.com/api/fiidiiTradeReact"
MONEYCONTROL_URL = "https://www.moneycontrol.com/stocks/marketstats/fii_dii_activity/index.php"

_LOCK = threading.Lock()


def _ensure_dir() -> None:
    os.makedirs(DATA_DIR, exist_ok=True)


def _read_json(path: str, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _write_json(path: str, payload) -> None:
    _ensure_dir()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f)
    os.replace(tmp, path)


def _trading_days(count: int) -> List[datetime.date]:
    """Last `count` weekdays (NSE holidays simply 404 and are skipped)."""
    out: List[datetime.date] = []
    day = datetime.datetime.now(IST).date()
    while len(out) < count:
        if day.weekday() < 5:
            out.append(day)
        day -= datetime.timedelta(days=1)
    return list(reversed(out))


def _num(value: Any) -> float:
    try:
        return float(str(value).replace(",", "").strip())
    except Exception:
        return 0.0


def fetch_participant_oi(days: int = 30) -> List[Dict[str, Any]]:
    """Real participant-wise index-futures OI from NSE archives."""
    cached = {row.get("date"): row for row in _read_json(OI_FILE, []) if row.get("date")}
    wanted = _trading_days(days)
    # Always retry the two most recent sessions in case the file was published late.
    recent = {d.isoformat() for d in wanted[-2:]}
    missing = [d for d in wanted if d.isoformat() not in cached or d.isoformat() in recent]

    for day in missing:
        url = PARTICIPANT_URL % day.strftime("%d%m%Y")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=10) as res:
                raw = res.read().decode("utf-8", errors="ignore")
        except Exception:
            continue
        try:
            rows = list(csv.reader(io.StringIO(raw)))
        except Exception:
            continue
        header = None
        for row in rows:
            if row and str(row[0]).strip().lower() == "client type":
                header = [str(c).strip() for c in row]
                break
        if not header:
            continue
        idx = {name: i for i, name in enumerate(header)}
        long_col = idx.get("Future Index Long")
        short_col = idx.get("Future Index Short")
        if long_col is None or short_col is None:
            continue
        by_participant: Dict[str, Dict[str, int]] = {}
        for row in rows:
            if not row or not str(row[0]).strip():
                continue
            name = str(row[0]).strip().upper()
            if name not in ("CLIENT", "DII", "FII", "PRO"):
                continue
            try:
                long_qty = int(float(str(row[long_col]).replace(",", "").strip() or 0))
                short_qty = int(float(str(row[short_col]).replace(",", "").strip() or 0))
            except Exception:
                continue
            by_participant[name] = {"long": long_qty, "short": short_qty}
        if not by_participant:
            continue

        def block(name: str) -> Dict[str, int]:
            vals = by_participant.get(name, {"long": 0, "short": 0})
            return {
                "net_index_futures": vals["long"] - vals["short"],
                "long_index_futures": vals["long"],
                "short_index_futures": vals["short"],
            }

        iso = day.isoformat()
        cached[iso] = {
            "date": iso,
            "FII": block("FII"),
            "DII": block("DII"),
            "Client": block("CLIENT"),
            "CLIENT": {"net_index_futures": block("CLIENT")["net_index_futures"]},
            "Pro": block("PRO"),
            "PRO": {"net_index_futures": block("PRO")["net_index_futures"]},
            "source": "NSE participant-wise OI archive",
        }
        time.sleep(0.15)

    ordered = [cached[k] for k in sorted(cached)][-max(days, 30):]
    if ordered:
        _write_json(OI_FILE, ordered)
    return ordered


def _cash_from_moneycontrol() -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    try:
        req = urllib.request.Request(MONEYCONTROL_URL, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=15) as res:
            html = res.read().decode("utf-8", errors="ignore")
        match = re.search(
            r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
            html, re.S)
        if not match:
            return out
        payload = json.loads(match.group(1))
        rows = (payload.get("props", {}).get("pageProps", {})
                .get("FiiDiiData", {}).get("fiiDiiData") or [])
        for row in rows:
            date = str(row.get("date") or "").strip()
            if not date:
                continue
            fii = _num(row.get("fiiCM"))
            dii = _num(row.get("diiCM"))
            out[date] = {
                "date": date,
                "trade_date": date,
                "fii_net": round(fii, 2),
                "dii_net": round(dii, 2),
                "total": round(fii + dii, 2),
                "total_net": round(fii + dii, 2),
                "net_institutional": round(fii + dii, 2),
                "fiiNetCr": round(fii, 2),
                "diiNetCr": round(dii, 2),
                "netInstitutionalCr": round(fii + dii, 2),
                "source": "Moneycontrol / NSE FII-DII cash activity",
            }
    except Exception:
        pass
    return out


def _cash_from_nse() -> Optional[Dict[str, Any]]:
    try:
        req = urllib.request.Request(NSE_CASH_URL, headers={
            "User-Agent": UA,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": "https://www.nseindia.com/reports/fii-dii",
            "X-Requested-With": "XMLHttpRequest",
        })
        with urllib.request.urlopen(req, timeout=12) as res:
            rows = json.loads(res.read().decode("utf-8", errors="ignore"))
        fii = dii = None
        date = None
        for row in rows or []:
            cat = str(row.get("category") or "").upper()
            if "FII" in cat:
                fii = _num(row.get("netValue"))
                date = date or str(row.get("date") or "")
            elif "DII" in cat:
                dii = _num(row.get("netValue"))
                date = date or str(row.get("date") or "")
        if fii is None or dii is None or not date:
            return None
        iso = datetime.datetime.strptime(date, "%d-%b-%Y").date().isoformat()
        return {
            "date": iso,
            "trade_date": iso,
            "fii_net": round(fii, 2),
            "dii_net": round(dii, 2),
            "total": round(fii + dii, 2),
            "total_net": round(fii + dii, 2),
            "net_institutional": round(fii + dii, 2),
            "fiiNetCr": round(fii, 2),
            "diiNetCr": round(dii, 2),
            "netInstitutionalCr": round(fii + dii, 2),
            "source": "NSE FII/FPI & DII provisional cash data",
        }
    except Exception:
        return None


def fetch_cash_flows() -> List[Dict[str, Any]]:
    """Real FII/DII cash-market net flows (Cr). Latest day from NSE, history from MC."""
    with _LOCK:
        cached = {row.get("date"): row for row in _read_json(CASH_FILE, []) if row.get("date")}
        for date, row in _cash_from_moneycontrol().items():
            cached[date] = row
        latest = _cash_from_nse()
        if latest and latest.get("date"):
            cached[latest["date"]] = latest
        ordered = [cached[k] for k in sorted(cached)]
        if ordered:
            _write_json(CASH_FILE, ordered)
        return ordered


def load_cash_flows() -> List[Dict[str, Any]]:
    return _read_json(CASH_FILE, [])


def load_oi() -> List[Dict[str, Any]]:
    return _read_json(OI_FILE, [])


def refresh(days: int = 30) -> Dict[str, int]:
    cash = fetch_cash_flows()
    oi = fetch_participant_oi(days)
    return {"cash": len(cash), "oi": len(oi)}


if __name__ == "__main__":
    print(refresh(30))
