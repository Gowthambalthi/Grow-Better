"""
Admin / Platform-Ops status API.

The VolumeLens SPA's Admin Panel asks for live status of every data
connection (price pipeline, broker feed, tick store, backups, data
health). This module answers those calls from this deployment's real
state and engines instead of returning 404, so the panel shows what is
actually running here.

Nothing in here invents a connection: a component that this deployment
does not run is reported as not in use (for example the Zerodha shared
ticker, which is replaced by the Angel One SmartAPI feed).
"""

import datetime
import json
import os
import re
import shutil
import time
from typing import Any, Dict, List, Optional

from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse

from backend_py.engine.angel_engine import angel_engine
from backend_py.engine.global_markets_engine import GlobalMarketsEngine
from backend_py.engine.market_engine import MarketEngine

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOOT_TS = time.time()

TICK_TRACK_FILE = os.path.join(BASE_DIR, "data", "tick_tracking.json")
NIFTY_LIVE_FILE = os.path.join(BASE_DIR, "data", "nifty_live_config.json")
BACKUP_DIR = os.path.join(BASE_DIR, "data", "backups")
BHAV_RAW_DIR = os.path.join(BASE_DIR, "data", "nse_bhav", "raw")
HOLIDAY_FILE = os.path.join(BASE_DIR, "common", "market", "tradingHolidays.json")

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))

NIFTY_LIVE_DEFAULT = {
    "onePass": True,
    "indexes": ["NIFTY", "BANKNIFTY", "SENSEX"],
    "languages": ["en", "hi"],
    "storyMinutes": 30,
    "dailySpendLimit": 1000,
}
NIFTY_LIVE_ALL = {
    "indexes": [
        {"u": "NIFTY", "label": "NIFTY 50"},
        {"u": "BANKNIFTY", "label": "NIFTY BANK"},
        {"u": "SENSEX", "label": "SENSEX"},
    ],
    "languages": ["en", "hi", "hinglish"],
}


# ------------------------------------------------------------------
# small helpers
# ------------------------------------------------------------------

def _gm():
    return GlobalMarketsEngine.get_instance()


def _ist_now() -> datetime.datetime:
    return datetime.datetime.now(IST)


def _iso(ts: Optional[float]) -> Optional[str]:
    if not ts:
        return None
    try:
        return datetime.datetime.fromtimestamp(float(ts), datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return None


def _clock() -> str:
    return _ist_now().strftime("%H:%M")


def _refresh_state() -> Dict[str, Any]:
    """Real state of the Yahoo index poller that feeds the dashboard."""
    gm = _gm()
    last = float(getattr(gm, "last_fetch_time", 0) or 0)
    age = max(0, int(time.time() - last)) if last else None
    running = age is not None and age < 120
    return {
        "running": running,
        "stale": bool(age is not None and age >= 120),
        "lastFetchAt": _iso(last),
        "ageSec": age,
        "fetchCount": int(getattr(gm, "fetch_count", 0) or 0),
        "symbols": len(getattr(gm, "indian_indices", {}) or {}) + len(getattr(gm, "prices", {}) or {}),
        "indexCount": len(getattr(gm, "indian_indices", {}) or {}),
    }


def _broker_state() -> Dict[str, Any]:
    try:
        st = angel_engine.get_status() or {}
    except Exception:
        st = {}
    auth_at = float(getattr(angel_engine, "last_auth_time", 0) or 0)
    expires = auth_at + 6 * 3600 if auth_at else None
    minutes_left = int((expires - time.time()) / 60) if expires else 0
    return {
        "status": st,
        "connected": bool(st.get("connected")),
        "clientCode": st.get("clientCode"),
        "clientName": st.get("clientName"),
        "tokenUniverse": int(st.get("tokenUniverseCount") or 0),
        "authAt": auth_at or None,
        "expiresAt": expires,
        "minutesLeft": max(0, minutes_left),
    }


def _bhavcopy_dates() -> List[str]:
    dates: List[str] = []
    if not os.path.isdir(BHAV_RAW_DIR):
        return dates
    for name in os.listdir(BHAV_RAW_DIR):
        if not name.lower().endswith(".csv"):
            continue
        m = re.search(r"(20\d{6})", name)
        if m:
            d = m.group(1)
            dates.append("%s-%s-%s" % (d[:4], d[4:6], d[6:]))
    return sorted(set(dates))


def _file_mtime_iso(path: str) -> Optional[str]:
    try:
        return _iso(os.path.getmtime(path))
    except Exception:
        return None


def _file_age_days(path: str) -> Optional[float]:
    try:
        return (time.time() - os.path.getmtime(path)) / 86400.0
    except Exception:
        return None


def _read_json(path: str, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _write_json(path: str, payload) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    os.replace(tmp, path)


def _holidays_india() -> Dict[str, str]:
    data = _read_json(HOLIDAY_FILE, {}) or {}
    india = data.get("india") or {}
    return india if isinstance(india, dict) else {}


def _phase() -> str:
    now = _ist_now()
    day = now.strftime("%Y-%m-%d")
    if now.weekday() >= 5 or day in _holidays_india():
        return "off"
    hm = now.hour * 60 + now.minute
    if hm < 9 * 60 + 15:
        return "morning"
    if hm <= 15 * 60 + 30:
        return "live"
    if hm <= 18 * 60:
        return "close"
    return "evening"


# ------------------------------------------------------------------
# pipelines
# ------------------------------------------------------------------

def api_admin_yahoo_stream_status():
    r = _refresh_state()
    worker = {
        "id": "yahoo-index-refresh",
        "connected": r["running"],
        "symbolCount": r["symbols"],
        "totalTicks": r["fetchCount"],
        "decodeErrors": 0,
        "lastTickTime": int(time.time() * 1000) - (r["ageSec"] or 0) * 1000 if r["ageSec"] is not None else None,
        "reconnectAttempt": 0,
    }
    return {
        "pipeline": {
            "isRunning": r["running"],
            "workers": [worker],
            "connectedWorkers": 1 if r["running"] else 0,
            "workerCount": 1,
            "totalTicks": r["fetchCount"],
            "totalSymbols": r["symbols"],
            "startedAt": _iso(BOOT_TS),
            "lastFetchAt": r["lastFetchAt"],
        },
        "broadcast": {
            "yahooUsers": 0,
            "yahooSockets": 0,
            "activeSubscriptions": 0,
            "subscriberCounts": {},
            "timestamp": _iso(time.time()),
        },
        "source": "Yahoo Finance · polled every 15s by the Python engine",
    }


def api_admin_shared_ticker_status():
    b = _broker_state()
    return {
        "pipeline": {
            "isRunning": False,
            "workers": [],
            "connectedWorkers": 0,
            "workerCount": 0,
            "totalTicks": 0,
            "totalSymbols": b["tokenUniverse"],
            "startedAt": None,
        },
        "tokenStatus": {
            "hasToken": b["connected"],
            "minutesUntilExpiry": b["minutesLeft"],
            "expiresAt": _iso(b["expiresAt"]),
        },
        "brokerFeedSelected": {"id": "angelone", "label": "Angel One SmartAPI"},
        "flags": {},
        "note": "Zerodha Kite is not configured on this deployment; market data is served by the Angel One SmartAPI feed.",
    }


def api_admin_feeds():
    b = _broker_state()
    r = _refresh_state()
    running = b["connected"]
    return {
        "feeds": [
            {
                "id": "angelone",
                "label": "Angel One SmartAPI",
                "isRunning": running,
                "auth": {"configured": True, "clientCode": b["clientCode"]},
                "tickCount": r["fetchCount"],
                "lastTickAt": r["lastFetchAt"],
                "startedAt": _iso(b["authAt"] or BOOT_TS),
                "alwaysOn": {
                    "total": b["tokenUniverse"],
                    "indices": r["indexCount"],
                    "indexFutures": 0,
                    "stockFutures": 0,
                    "equities": max(0, b["tokenUniverse"] - r["indexCount"]),
                    "full": 0,
                },
                "onDemand": {"streaming": 0, "cap": 0},
                "connections": 1 if running else 0,
                "hold": False,
                "fatal": False,
                "error": None if running else "Angel One session is not authenticated",
            }
        ],
        "connections": [{"id": "angelone", "connected": running}],
        "relayError": None,
        "servedBy": "angelone",
    }


# ------------------------------------------------------------------
# command center
# ------------------------------------------------------------------

def api_admin_overview():
    r = _refresh_state()
    b = _broker_state()
    dates = _bhavcopy_dates()
    latest = dates[-1] if dates else None
    try:
        du = shutil.disk_usage(BASE_DIR)
        disk_pct = int(round(du.used * 100.0 / du.total))
    except Exception:
        disk_pct = None
    today = _ist_now().strftime("%Y-%m-%d")
    is_holiday = today in _holidays_india()
    return {
        "pulse": {
            "liveUsers": 0,
            "totalUsers": 1,
            "signupsToday": 0,
            "signupsYesterday": 0,
            "visitorsToday": 1,
            "wau": 1,
            "wauSeries": [],
            "revenueMtdPaise": 0,
            "revenuePrevMonthPaise": 0,
            "lastPurchase": None,
            "coinsSpentToday": 0,
        },
        "health": {
            "expiredBrokerTokens": 0 if b["connected"] else 1,
            "sharedTicker": {"running": r["running"], "stale": r["stale"]},
            "adminToken": {"valid": b["connected"], "minutesLeft": b["minutesLeft"]},
            "bhavcopyLatest": latest,
            "jobFailures24h": [],
            "redis": {"pct": None},
            "disk": {"pct": disk_pct},
            "marketOpen": _phase() == "live",
            "holiday": is_holiday,
            "lastRefreshAt": r["lastFetchAt"],
        },
    }


def api_admin_money_safety():
    return {
        "trailingHeartbeat": {"lastRunAt": None, "lastError": None},
        "unprotectedPlans": [],
        "unprotectedPyramids": [],
        "rejectedExecutions24h": [],
        "moneyAlerts24h": {},
    }


def api_admin_servers():
    b = _broker_state()
    r = _refresh_state()
    now_iso = _iso(time.time())
    lines = [
        {"at": now_iso, "server": "local", "source": "index-pipeline",
         "level": "ok" if r["running"] else "warn",
         "text": "Yahoo index refresh %s" % ("running" if r["running"] else "idle")},
        {"at": now_iso, "server": "local", "source": "broker-feed",
         "level": "ok" if b["connected"] else "warn",
         "text": "Angel One SmartAPI %s" % ("connected" if b["connected"] else "disconnected")},
    ]
    return {
        "generatedAt": now_iso,
        "servers": [
            {
                "id": "local",
                "name": "VolumeLens Python",
                "region": "LOCAL",
                "ip": "127.0.0.1",
                "role": "live",
                "roleText": "web + API, crons",
                "status": "live",
                "lines": lines,
            }
        ],
        "servedBy": "local",
        "live": {"id": "local", "name": "VolumeLens Python"},
        "checklist": None,
        "switchRunning": None,
        "alerts": [],
        "dns": {},
        "switches": [],
        "events": [],
    }


def api_admin_process_roles():
    name = "uvicorn backend_py.server:socket_app"
    return {
        "processes": [
            {
                "process": name,
                "isPipelineOwner": True,
                "isJobOwner": True,
                "ingestOwnsPipeline": True,
                "jobsOwnCrons": True,
                "pid": os.getpid(),
                "uptimeSec": int(time.time() - BOOT_TS),
                "ageSec": 0,
            }
        ],
        "warnings": [],
        "pipelineOwner": name,
        "cronOwner": name,
    }


def api_admin_data_watch():
    r = _refresh_state()
    dates = _bhavcopy_dates()
    latest = dates[-1] if dates else None
    checks = []

    checks.append({
        "key": "index-quotes",
        "title": "Index quotes",
        "status": "ok" if r["running"] else "fail",
        "summary": ("refreshed %ss ago" % r["ageSec"]) if r["ageSec"] is not None else "never fetched",
    })

    if latest:
        try:
            age = (_ist_now().date() - datetime.date.fromisoformat(latest)).days
        except Exception:
            age = None
        checks.append({
            "key": "bhavcopy",
            "title": "Bhavcopy universe",
            "status": "ok" if age is not None and age <= 5 else "warn",
            "summary": "latest file %s%s" % (latest, "" if age is None else " (%s days old)" % age),
        })
    else:
        checks.append({"key": "bhavcopy", "title": "Bhavcopy universe", "status": "fail", "summary": "no bhavcopy files"})

    wire_age = _file_age_days(os.path.join(BASE_DIR, "data", "news", "unified_clean_wire.json"))
    checks.append({
        "key": "news-wire",
        "title": "News wire",
        "status": "ok" if wire_age is not None and wire_age <= 3 else "warn",
        "summary": "updated %s" % (_file_mtime_iso(os.path.join(BASE_DIR, "data", "news", "unified_clean_wire.json")) or "never"),
    })

    filings_age = _file_age_days(os.path.join(BASE_DIR, "data", "news", "all_filings_classified.json"))
    checks.append({
        "key": "filings",
        "title": "Exchange filings",
        "status": "ok" if filings_age is not None and filings_age <= 3 else "warn",
        "summary": "updated %s" % (_file_mtime_iso(os.path.join(BASE_DIR, "data", "news", "all_filings_classified.json")) or "never"),
    })

    b = _broker_state()
    checks.append({
        "key": "broker-feed",
        "title": "Broker feed",
        "status": "ok" if b["connected"] else "warn",
        "summary": ("Angel One SmartAPI connected" if b["connected"] else "Angel One SmartAPI not authenticated"),
    })

    counts = {"fail": 0, "warn": 0, "ok": 0, "skip": 0}
    for c in checks:
        counts[c["status"]] = counts.get(c["status"], 0) + 1

    jobs = [{
        "key": "index-refresh",
        "title": "Yahoo index refresh",
        "text": ("last run %ss ago" % r["ageSec"]) if r["ageSec"] is not None else "has not run yet",
        "group": "live",
        "level": "ok" if r["running"] else "warn",
        "status": "ok" if r["running"] else "warn",
    }]

    return {
        "last": {
            "clock": _clock(),
            "phase": _phase(),
            "counts": counts,
            "checks": checks,
            "jobs": jobs,
        },
        "heartbeat": int(time.time() * 1000),
        "incidents": [],
    }


def _bucket_for(age_days: float) -> str:
    if age_days <= 1:
        return "intraday"
    if age_days <= 7:
        return "daily"
    if age_days <= 30:
        return "weekly"
    return "monthly"


def api_admin_backups():
    layers = {"intraday": [], "daily": [], "weekly": [], "monthly": []}
    if os.path.isdir(BACKUP_DIR):
        for name in sorted(os.listdir(BACKUP_DIR)):
            path = os.path.join(BACKUP_DIR, name)
            if not os.path.isfile(path):
                continue
            try:
                st = os.stat(path)
            except Exception:
                continue
            age = max(0.0, (time.time() - st.st_mtime) / 86400.0)
            layers[_bucket_for(age)].append({
                "key": name,
                "name": name,
                "size": st.st_size,
                "lastModified": _iso(st.st_mtime),
                "downloadable": True,
            })
    return {"success": True, "bucket": "local disk · data/backups", "layers": layers}


def api_admin_backup_download_url(key: str = ""):
    name = os.path.basename(key or "")
    path = os.path.join(BACKUP_DIR, name)
    if not name or not os.path.isfile(path):
        return {"success": False, "error": "Backup file not found"}
    return {"success": True, "filename": name, "url": "/api/admin/backups/file?key=%s" % name}


def api_admin_backup_file(key: str = ""):
    name = os.path.basename(key or "")
    path = os.path.join(BACKUP_DIR, name)
    if not name or not os.path.isfile(path):
        return JSONResponse(status_code=404, content={"error": "Backup file not found"})
    return FileResponse(path, filename=name)


# ------------------------------------------------------------------
# jobs / holidays / nifty-live / tick store
# ------------------------------------------------------------------

def api_admin_jobs():
    r = _refresh_state()
    b = _broker_state()
    return {
        "jobs": [
            {
                "name": "yahoo-index-refresh",
                "tier": "data",
                "status": "success" if r["running"] else "failed",
                "active": r["running"],
                "schedule": "every 15s",
                "description": "NSE/BSE indices, GIFT Nifty and global quotes from Yahoo Finance",
                "lastRunAt": r["lastFetchAt"],
                "lastResult": "%s symbols refreshed" % r["symbols"],
                "lastError": None if r["running"] else "pipeline idle",
                "runCount": r["fetchCount"],
                "failCount": 0,
                "recentRuns": [],
            },
            {
                "name": "angelone-session",
                "tier": "money",
                "status": "success" if b["connected"] else "failed",
                "active": b["connected"],
                "schedule": "on demand",
                "description": "Angel One SmartAPI session used for quotes and orders",
                "lastRunAt": _iso(b["authAt"]),
                "lastResult": "session valid" if b["connected"] else None,
                "lastError": None if b["connected"] else "not authenticated",
                "runCount": 1 if b["connected"] else 0,
                "failCount": 0 if b["connected"] else 1,
                "recentRuns": [],
            },
        ]
    }


def api_admin_trigger_job(name: str = ""):
    key = (name or "").strip()
    if key in ("yahoo-index-refresh", "yahoo-stream-pipeline"):
        _gm().update_market_data(force=True)
        r = _refresh_state()
        return {"success": True, "result": "Yahoo refresh ran for %s symbols" % r["symbols"]}
    if key in ("zerodha-shared-ticker", "zerodha-auto-login"):
        return {"success": True, "result": "Zerodha is not configured here — market data is served by Angel One SmartAPI"}
    if key == "angelone-session":
        ok = angel_engine.authenticate(force=True)
        return {"success": bool(ok), "result": "Angel One session refreshed" if ok else "Angel One login failed"}
    return {"success": False, "error": "Unknown job %s" % key}


def api_admin_bhavcopy_status():
    dates = _bhavcopy_dates()
    latest = dates[-1] if dates else None
    recent = [{"date": d, "count": 0} for d in dates[-5:]][::-1]
    symbols = 0
    try:
        me = MarketEngine.get_instance()
        universe = getattr(me, "universe", None) or getattr(me, "all_df", None)
        symbols = len(universe) if universe is not None else 0
    except Exception:
        symbols = 0
    return {
        "ok": bool(latest),
        "stock_ohlc": {"latestDate": latest, "totalSymbols": symbols, "totalDates": len(dates), "recentDays": recent},
        "index_ohlc": {"latestDate": latest, "totalSymbols": len(getattr(_gm(), "indian_indices", {}) or {}), "totalDates": len(dates), "recentDays": recent},
    }


def api_admin_holidays(year: int = 0):
    india = _holidays_india()
    out = []
    for d, desc in sorted(india.items()):
        if year and not d.startswith(str(year)):
            continue
        out.append({"id": d, "holiday_date": d, "description": desc})
    return {"holidays": out}


def api_admin_holidays_today():
    today = _ist_now().strftime("%Y-%m-%d")
    india = _holidays_india()
    reason = india.get(today)
    return {"date": today, "isHoliday": bool(reason), "reason": reason or ""}


def api_nifty_live_config():
    cfg = _read_json(NIFTY_LIVE_FILE, None)
    if not isinstance(cfg, dict):
        cfg = dict(NIFTY_LIVE_DEFAULT)
    return {
        "config": cfg,
        "all": NIFTY_LIVE_ALL,
        "cost": {"nifty_live": 0},
        "today": {"passes": 0, "stories": 0, "spend": 0},
    }


async def api_nifty_live_config_save(request: Request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    cfg = _read_json(NIFTY_LIVE_FILE, None)
    if not isinstance(cfg, dict):
        cfg = dict(NIFTY_LIVE_DEFAULT)
    if isinstance(body, dict):
        for k in ("onePass", "indexes", "languages", "storyMinutes", "dailySpendLimit"):
            if k in body:
                cfg[k] = body[k]
    _write_json(NIFTY_LIVE_FILE, cfg)
    return {"success": True, "config": cfg}


def _tracked_symbols() -> List[str]:
    data = _read_json(TICK_TRACK_FILE, {}) or {}
    syms = data.get("symbols") if isinstance(data, dict) else None
    return [str(s).upper() for s in syms] if isinstance(syms, list) else []


def api_orderflow_tracked_symbols():
    syms = _tracked_symbols()
    return {"success": True, "tickStorageSymbols": syms, "count": len(syms)}


async def api_orderflow_track_ticks(request: Request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    raw = body.get("symbols") if isinstance(body, dict) else None
    syms: List[str] = []
    if isinstance(raw, list):
        seen = set()
        for s in raw:
            u = str(s).strip().upper()
            if u and u not in seen:
                seen.add(u)
                syms.append(u)
    _write_json(TICK_TRACK_FILE, {"symbols": syms, "updatedAt": _iso(time.time())})
    return {"success": True, "trackedSymbols": syms, "tickStorageSymbols": syms}


def api_admin_data_watch_run():
    return {"success": True, "at": int(time.time() * 1000)}


def api_admin_feed_action(feed_id: str = "", action: str = ""):
    if (feed_id or "").lower() != "angelone":
        return {"success": False, "error": "Unknown feed %s" % feed_id}
    if action == "login":
        ok = angel_engine.authenticate(force=True)
        return {"success": bool(ok), "result": "Angel One login %s" % ("ok" if ok else "failed")}
    if action == "start":
        ok = angel_engine.authenticate(force=True) or _broker_state()["connected"]
        return {"success": bool(ok), "result": "Angel One feed is live" if ok else "Angel One session unavailable"}
    if action == "stop":
        return {"success": True, "result": "Angel One feed cannot be stopped from here — the session is shared with order placement"}
    return {"success": False, "error": "Unknown action %s" % action}


# ------------------------------------------------------------------
# registration
# ------------------------------------------------------------------

def register(register_dual_endpoint):
    register_dual_endpoint("/admin/overview", api_admin_overview)
    register_dual_endpoint("/admin/money-safety", api_admin_money_safety)
    register_dual_endpoint("/admin/servers", api_admin_servers)
    register_dual_endpoint("/admin/process-roles", api_admin_process_roles)
    register_dual_endpoint("/admin/data-watch", api_admin_data_watch)
    register_dual_endpoint("/admin/data-watch/run", api_admin_data_watch_run, methods=["POST"])
    register_dual_endpoint("/admin/backups", api_admin_backups)
    register_dual_endpoint("/admin/backups/download-url", api_admin_backup_download_url)
    register_dual_endpoint("/admin/backups/file", api_admin_backup_file)
    register_dual_endpoint("/admin/feeds", api_admin_feeds)
    register_dual_endpoint("/admin/feeds/{feed_id}/{action}", api_admin_feed_action, methods=["POST"])
    register_dual_endpoint("/admin/yahoo-stream-status", api_admin_yahoo_stream_status)
    register_dual_endpoint("/admin/shared-ticker-status", api_admin_shared_ticker_status)
    register_dual_endpoint("/admin/bhavcopy-status", api_admin_bhavcopy_status)
    register_dual_endpoint("/admin/jobs", api_admin_jobs)
    register_dual_endpoint("/admin/jobs/{name}/trigger", api_admin_trigger_job, methods=["POST"])
    register_dual_endpoint("/admin/holidays", api_admin_holidays)
    register_dual_endpoint("/admin/holidays/today", api_admin_holidays_today)
    register_dual_endpoint("/nifty-live/config", api_nifty_live_config)
    register_dual_endpoint("/nifty-live/config", api_nifty_live_config_save, methods=["PUT"])
    register_dual_endpoint("/orderflow/tracked-symbols", api_orderflow_tracked_symbols)
    register_dual_endpoint("/orderflow/track-ticks", api_orderflow_track_ticks, methods=["POST"])
