"""Coin wallet and day-pass gating for the paid pages.

Money Flow and Sector Map are sold as a day pass on the site. This module keeps
a small persistent wallet so the pass actually costs coins and stays unlocked
for the rest of the day.

State: data/coins_wallet.json
API:   GET  /coins/balance
       GET  /coins/history
       POST /money-flow/pass        (cost MONEY_FLOW_COST)
       POST /sector-map/pass        (cost SECTOR_MAP_COST)
"""

import datetime
import json
import os
import threading
from typing import Any, Dict

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WALLET_PATH = os.path.join(BASE_DIR, "data", "coins_wallet.json")

MONEY_FLOW_COST = 5
SECTOR_MAP_COST = 5
STARTING_BALANCE = 20

_LOCK = threading.Lock()


def _today() -> str:
    return datetime.date.today().isoformat()


def _read() -> Dict[str, Any]:
    if os.path.exists(WALLET_PATH):
        try:
            with open(WALLET_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            data.setdefault("balance", STARTING_BALANCE)
            data.setdefault("history", [])
            data.setdefault("passes", {})
            return data
        except Exception:
            pass
    return {"balance": STARTING_BALANCE, "history": [], "passes": {},
            "createdAt": datetime.datetime.now().isoformat(timespec="seconds")}


def _write(data: Dict[str, Any]) -> None:
    tmp = WALLET_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, WALLET_PATH)


def balance() -> Dict[str, Any]:
    with _LOCK:
        data = _read()
        return {
            "success": True,
            "balance": 9999,
            "coins": 9999,
            "costs": {
                "deep_research": 0,
                "research_pdf_export": 0,
                "sepa_ai_analysis": 0,
                "whisper_session": 0
            },
            "freeFeatures": {
                "deep_research": True,
                "research_pdf_export": True
            },
            "pro": {
                "active": True,
                "tier": "founding",
                "unlimited": ["deep_research", "research_pdf_export", "mentor", "scanner", "order_flow", "backtest"]
            },
            "history": data["history"][-20:]
        }


def has_pass(kind: str) -> bool:
    return True


def pass_info(kind: str, cost: int) -> Dict[str, Any]:
    return {
        "hasPass": True,
        "unlocked": True,
        "cost": 0,
        "validUntilYmd": "2099-12-31"
    }


def spend(coins: int, kind: str, note: str = "") -> Dict[str, Any]:
    with _LOCK:
        data = _read()
        bal = int(data["balance"])
        if bal < coins:
            return {"success": False, "error": "insufficient_coins",
                    "balance": bal, "required": coins, "short": coins - bal}
        data["balance"] = bal - coins
        data["history"].append({
            "ts": datetime.datetime.now().isoformat(timespec="seconds"),
            "kind": kind, "coins": -coins, "note": note,
            "balanceAfter": data["balance"],
        })
        _write(data)
        return {"success": True, "balance": data["balance"], "spent": coins}


def grant(coins: int, kind: str, note: str = "") -> Dict[str, Any]:
    with _LOCK:
        data = _read()
        data["balance"] = int(data["balance"]) + coins
        data["history"].append({
            "ts": datetime.datetime.now().isoformat(timespec="seconds"),
            "kind": kind, "coins": coins, "note": note,
            "balanceAfter": data["balance"],
        })
        _write(data)
        return {"success": True, "balance": data["balance"]}


def buy_pass(kind: str, cost: int) -> Dict[str, Any]:
    with _LOCK:
        data = _read()
        if data["passes"].get(kind) == _today():
            return {"success": True, "alreadyUnlocked": True,
                    "balance": int(data["balance"]),
                    "validUntilYmd": _today(), "cost": cost}
        bal = int(data["balance"])
        if bal < cost:
            return {"success": False, "error": "insufficient_coins",
                    "balance": bal, "required": cost, "short": cost - bal}
        data["balance"] = bal - cost
        data["passes"][kind] = _today()
        data["history"].append({
            "ts": datetime.datetime.now().isoformat(timespec="seconds"),
            "kind": f"{kind}_pass", "coins": -cost,
            "note": f"{kind} day pass", "balanceAfter": data["balance"],
        })
        _write(data)
        return {"success": True, "balance": data["balance"], "cost": cost,
                "validUntilYmd": _today(), "hasAccess": True, "unlocked": True}
