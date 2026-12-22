"""Mutual Funds & Stock Holdings SQLite API backed by data/hdfc_mutual_funds.db and data/stock_holdings.db."""
from __future__ import annotations

import os
import re
import sqlite3
import threading
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MF_DB_PATH = os.path.join(BASE_DIR, "data", "hdfc_mutual_funds.db")
SH_DB_PATH = os.path.join(BASE_DIR, "data", "stock_holdings.db")

_LOCK = threading.Lock()
_SUMMARY_CACHE: Optional[List[Dict[str, Any]]] = None
_METRICS_CACHE: Optional[Dict[str, Dict[str, Any]]] = None

_CLEAN_RE = [
    re.compile(r"\s*\(erstwhile[^)]*\)", re.I),
    re.compile(r"\s*-\s*direct plan.*$", re.I),
    re.compile(r"\s*-\s*regular plan.*$", re.I),
    re.compile(r"\s*direct plan.*$", re.I),
    re.compile(r"\s*regular plan.*$", re.I),
    re.compile(r"\s*direct growth.*$", re.I),
    re.compile(r"\s*direct idcw.*$", re.I),
    re.compile(r"\s*-\s*growth.*$", re.I),
    re.compile(r"\s*-\s*idcw.*$", re.I),
    re.compile(r"\s+growth(\s+option)?$", re.I),
    re.compile(r"\s+idcw(\s+option)?$", re.I),
]

_DEBT_RE = re.compile(
    r"bond|gilt|g-sec|treasury|debenture|\bsdl\b|state development|corporate bond|"
    r"liquid|overnight|ultra short|low duration|short duration|money market|"
    r"banking and psu|dynamic bond|credit risk|credit opportunities|floating rate|"
    r"floater|maturity plan|\bfmp\b|income fund|conservative hybrid debt|nivesh|debt index|\bdebt\b",
    re.I,
)


def _clean_key(name: str) -> str:
    s = str(name or "")
    for pat in _CLEAN_RE:
        s = pat.sub("", s)
    return s.strip().lower()


def _connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _parse_nav_blob(points: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if not points:
        return out
    for part in str(points).split(","):
        if ":" not in part:
            continue
        d, v = part.split(":", 1)
        try:
            out.append({"navDate": d.strip(), "nav": float(v)})
        except Exception:
            continue
    return out


def _returns_from_nav(navs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if len(navs) < 2:
        return []
    last = navs[-1]
    try:
        last_dt = datetime.strptime(last["navDate"], "%Y-%m-%d")
    except Exception:
        return []
    out: List[Dict[str, Any]] = []
    for period, days in (("1D", 1), ("1M", 30), ("3M", 90), ("6M", 180), ("1Y", 365)):
        cutoff = (last_dt - timedelta(days=days)).strftime("%Y-%m-%d")
        win = [r for r in navs if r["navDate"] >= cutoff]
        if len(win) >= 2 and win[0]["nav"] > 0:
            out.append({
                "period": period,
                "returnValue": (last["nav"] - win[0]["nav"]) / win[0]["nav"] * 100.0,
                "asOfDate": last["navDate"],
            })
    return out


def _build_all_schemes_summary() -> List[Dict[str, Any]]:
    if not os.path.exists(MF_DB_PATH):
        return []
    conn = _connect(MF_DB_PATH)
    try:
        schemes = [dict(r) for r in conn.execute("SELECT * FROM mutual_fund_schemes").fetchall()]
        nav_blobs = conn.execute("SELECT schemeId, points FROM mutual_fund_nav_blob").fetchall()
        last_nav_date: Dict[str, str] = {}
        max_date_str = ""
        for r in nav_blobs:
            pts = str(r["points"] or "")
            if "," in pts:
                last_pair = pts[pts.rfind(",") + 1 :]
            else:
                last_pair = pts
            d = last_pair.split(":", 1)[0].strip()
            if len(d) == 10:
                last_nav_date[r["schemeId"]] = d
                if d > max_date_str:
                    max_date_str = d

        cutoff_str = ""
        if max_date_str:
            try:
                cutoff_str = (datetime.strptime(max_date_str, "%Y-%m-%d") - timedelta(days=45)).strftime("%Y-%m-%d")
            except Exception:
                cutoff_str = ""

        best: Dict[str, tuple[int, Dict[str, Any]]] = {}
        for s in schemes:
            lnd = last_nav_date.get(s["id"], "")
            if cutoff_str and (not lnd or lnd < cutoff_str):
                continue
            cat = (s.get("category") or "").lower()
            if cat in ("debt", "money market"):
                continue
            if _DEBT_RE.search(s.get("schemeName") or ""):
                continue
            pl = (s.get("plan") or "").lower()
            op = (s.get("option") or "").lower()
            score = 0
            if "direct" in pl:
                score += 100
            elif "regular" in pl:
                score -= 100
            if "growth" in op:
                score += 1
            elif "idcw" in op:
                score -= 1
            key = _clean_key(s.get("schemeName") or "")
            prev = best.get(key)
            if not prev or score > prev[0] or (score == prev[0] and str(s["id"]) < str(prev[1]["id"])):
                best[key] = (score, s)

        deduped = [b[1] for b in best.values()]
        if not deduped:
            return []

        metrics_map: Dict[str, Dict[str, Any]] = {}
        for r in conn.execute("SELECT * FROM fund_metrics").fetchall():
            metrics_map[r["schemeId"]] = dict(r)

        ret_map: Dict[str, Dict[str, Dict[str, Any]]] = {}
        for r in conn.execute("SELECT schemeId, period, returnValue, asOfDate FROM mutual_fund_returns").fetchall():
            ret_map.setdefault(r["schemeId"], {})[r["period"]] = dict(r)

        aum_map: Dict[str, Dict[str, Any]] = {
            r["schemeId"]: dict(r) for r in conn.execute("SELECT * FROM mutual_fund_aum").fetchall()
        }
        nav_map: Dict[str, Dict[str, Any]] = {
            r["schemeId"]: dict(r) for r in conn.execute("SELECT * FROM mutual_fund_nav").fetchall()
        }

        port_map: Dict[str, List[Dict[str, Any]]] = {}
        for r in conn.execute("SELECT * FROM mutual_fund_portfolios ORDER BY portfolioDate DESC").fetchall():
            port_map.setdefault(r["schemeId"], []).append(dict(r))

        hold_map: Dict[int, List[Dict[str, Any]]] = {}
        for r in conn.execute(
            "SELECT portfolioId, securityName, isin, assetType, sector, weight FROM mutual_fund_holdings ORDER BY weight DESC"
        ).fetchall():
            lst = hold_map.setdefault(r["portfolioId"], [])
            if len(lst) < 5:
                lst.append(dict(r))

        blob_map: Dict[str, str] = {r["schemeId"]: r["points"] for r in nav_blobs}

        result: List[Dict[str, Any]] = []
        for s in deduped:
            sid = s["id"]
            s_rets = ret_map.get(sid, {})
            ret_1y = s_rets.get("1Y")
            aum = aum_map.get(sid)
            nav = nav_map.get(sid)
            ports = port_map.get(sid, [])
            latest_port = ports[0] if ports else None
            top_holdings = hold_map.get(latest_port["id"], []) if latest_port else []

            all_ret_rows = list(s_rets.values())
            nav_hist: Optional[List[Dict[str, Any]]] = None
            if not all_ret_rows and sid in blob_map:
                nav_hist = _parse_nav_blob(blob_map[sid])
                all_ret_rows = _returns_from_nav(nav_hist)

            returns_obj = {r["period"]: r["returnValue"] for r in all_ret_rows if r.get("period")}
            if "ALL" not in returns_obj and sid in blob_map:
                if nav_hist is None:
                    nav_hist = _parse_nav_blob(blob_map[sid])
                if len(nav_hist) > 2 and nav_hist[0]["nav"] > 0:
                    returns_obj["ALL"] = (nav_hist[-1]["nav"] - nav_hist[0]["nav"]) / nav_hist[0]["nav"] * 100.0

            score = 50
            if (returns_obj.get("1M") or 0) > 0:
                score += 5
            if (returns_obj.get("3M") or 0) > 0:
                score += 5
            if (returns_obj.get("6M") or 0) > 0:
                score += 5
            if (returns_obj.get("1Y") or 0) > 0:
                score += 10
            if (returns_obj.get("1Y") or 0) > 15:
                score += 5
            if aum and (aum.get("aum") or 0) > 1000:
                score += 5
            if top_holdings:
                score += 5

            result.append({
                "id": sid,
                "schemeCode": s.get("schemeCode"),
                "schemeName": s.get("schemeName"),
                "amc": s.get("amc"),
                "category": s.get("category"),
                "plan": s.get("plan"),
                "option": s.get("option"),
                "status": s.get("status"),
                "fundManager": s.get("fundManager"),
                "expenseRatio": s.get("expenseRatio"),
                "variantCount": 1,
                "return1Y": ret_1y["returnValue"] if ret_1y else returns_obj.get("1Y"),
                "return1YDate": ret_1y["asOfDate"] if ret_1y else None,
                "returns": returns_obj,
                "nav": nav["nav"] if nav else None,
                "navDate": nav["asOfDate"] if nav else None,
                "aum": aum["aum"] if aum else None,
                "aumDate": aum["asOfDate"] if aum else None,
                "investorCount": None,
                "aumChange1M": None,
                "aumChange3M": None,
                "aumChange6M": None,
                "aumChange1Y": None,
                "investorChange1M": None,
                "investorChange3M": None,
                "investorChange6M": None,
                "investorChange1Y": None,
                "latestPortfolioDate": latest_port["portfolioDate"] if latest_port else None,
                "availablePortfolioMonths": len(ports),
                "totalHoldings": latest_port.get("totalHoldings", 0) if latest_port else 0,
                "topHoldings": top_holdings,
                "metrics": metrics_map.get(sid),
                "confidenceScore": min(score, 100),
            })

        result.sort(key=lambda x: (x.get("aum") or 0, x.get("return1Y") or -999), reverse=True)
        return result
    finally:
        conn.close()


def _get_cached_summary() -> List[Dict[str, Any]]:
    global _SUMMARY_CACHE
    with _LOCK:
        if _SUMMARY_CACHE is None:
            _SUMMARY_CACHE = _build_all_schemes_summary()
        return _SUMMARY_CACHE


def get_all_schemes_summary(limit: int = 10) -> Dict[str, Any]:
    schemes = _get_cached_summary()
    total_aum = sum((s.get("aum") or 0) for s in schemes)
    total_stocks = sum((s.get("totalHoldings") or 0) for s in schemes)
    amcs = {s.get("amc") or "Unknown" for s in schemes}
    return {
        "success": True,
        "totalSchemes": len(schemes),
        "totalAmcs": len(amcs),
        "totalAum": total_aum,
        "totalStocks": round(total_stocks / 10),
        "schemes": schemes[: max(1, int(limit or 10))],
    }


def get_all_schemes(search: str = "", amc: str = "", category: str = "", limit: int = 200) -> Dict[str, Any]:
    schemes = _get_cached_summary()
    q = (search or "").strip().lower()
    a = (amc or "").strip().lower()
    c = (category or "").strip().lower()
    filtered = []
    for s in schemes:
        if q and q not in (s.get("schemeName") or "").lower() and q not in (s.get("amc") or "").lower():
            continue
        if a and a != "all" and (s.get("amc") or "").lower() != a:
            continue
        if c and c != "all" and c not in (s.get("category") or "").lower():
            continue
        filtered.append(s)
    return {
        "success": True,
        "total": len(filtered),
        "schemes": filtered[: max(1, int(limit or 200))],
    }


def get_amcs() -> Dict[str, Any]:
    schemes = _get_cached_summary()
    counts: Dict[str, int] = {}
    for s in schemes:
        name = s.get("amc") or "Unknown"
        counts[name] = counts.get(name, 0) + 1
    amcs = [{"amc": k, "count": v} for k, v in sorted(counts.items(), key=lambda kv: kv[1], reverse=True)]
    return {"success": True, "amcs": amcs}


def get_all_metrics() -> Dict[str, Any]:
    global _METRICS_CACHE
    with _LOCK:
        if _METRICS_CACHE is None:
            if not os.path.exists(MF_DB_PATH):
                _METRICS_CACHE = {}
            else:
                conn = _connect(MF_DB_PATH)
                try:
                    _METRICS_CACHE = {
                        r["schemeId"]: dict(r)
                        for r in conn.execute("SELECT * FROM fund_metrics").fetchall()
                    }
                finally:
                    conn.close()
        return {"success": True, "metrics": _METRICS_CACHE}


def get_stock_holdings(search: str = "", sector: str = "", sort: str = "funds", limit: int = 200) -> Dict[str, Any]:
    if not os.path.exists(SH_DB_PATH):
        return {"success": True, "totalStocks": 0, "stocks": []}
    conn = _connect(SH_DB_PATH)
    try:
        conds = []
        params: List[Any] = []
        if search:
            conds.append("(stockName LIKE ? OR normalizedName LIKE ? OR isin LIKE ?)")
            params.extend([f"%{search}%", f"%{search.upper()}%", f"%{search.upper()}%"])
        if sector and sector.lower() != "all":
            conds.append("sector = ?")
            params.append(sector)
        sql = "SELECT * FROM stocks"
        if conds:
            sql += " WHERE " + " AND ".join(conds)
        if sort == "weight":
            sql += " ORDER BY totalWeight DESC"
        elif sort == "value":
            sql += " ORDER BY totalMarketValue DESC"
        elif sort == "name":
            sql += " ORDER BY stockName ASC"
        else:
            sql += " ORDER BY totalFundsHolding DESC"
        sql += " LIMIT ?"
        params.append(int(limit or 200))
        stocks = [dict(r) for r in conn.execute(sql, params).fetchall()]
        total = conn.execute("SELECT COUNT(*) FROM stocks").fetchone()[0]
        total_funds = conn.execute("SELECT COUNT(*) FROM funds").fetchone()[0]
        return {"success": True, "totalStocks": total, "totalFunds": total_funds, "stocks": stocks}
    finally:
        conn.close()


def get_stock_holding_detail(stock_id: int) -> Dict[str, Any]:
    if not os.path.exists(SH_DB_PATH):
        return {"success": False, "funds": []}
    conn = _connect(SH_DB_PATH)
    try:
        stock_row = conn.execute("SELECT * FROM stocks WHERE id = ?", (stock_id,)).fetchone()
        funds = [
            dict(r)
            for r in conn.execute(
                """
                SELECT f.id as fundId, f.schemeName, f.amc, f.category, f.aum,
                       m.weight, m.marketValue, m.portfolioDate
                FROM stock_fund_map m
                JOIN funds f ON f.id = m.fundId
                WHERE m.stockId = ?
                ORDER BY m.weight DESC
                """,
                (stock_id,),
            ).fetchall()
        ]
        return {
            "success": True,
            "stock": dict(stock_row) if stock_row else None,
            "funds": funds,
        }
    finally:
        conn.close()


def get_stock_holding_sectors() -> Dict[str, Any]:
    if not os.path.exists(SH_DB_PATH):
        return {"success": True, "sectors": []}
    conn = _connect(SH_DB_PATH)
    try:
        rows = conn.execute(
            "SELECT sector, COUNT(*) as count FROM stocks WHERE sector IS NOT NULL AND sector != '' "
            "GROUP BY sector ORDER BY count DESC"
        ).fetchall()
        return {"success": True, "sectors": [dict(r) for r in rows]}
    finally:
        conn.close()
