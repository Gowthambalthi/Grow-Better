"""Build real fundamental dataset for the entire 1,006 liquid NSE stock universe.

Fetches trailing/forward PE, PB, ROE, Profit Margin, YoY Revenue & Earnings Growth,
Debt/Equity, Market Cap, Institutional & Promoter holdings via yfinance, plus
HDFC Mutual Fund scheme ownership from data/hdfc_equity_funds.json, and scores
each stock with an institutional Fundamental Quality Score (0-100).

Writes output to: data/fundamentals_universe.json
"""

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List

import yfinance as yf

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UNIVERSE_PATH = os.path.join(BASE_DIR, "data", "universe_filtered.json")
HDFC_PATH = os.path.join(BASE_DIR, "data", "hdfc_equity_funds.json")
OUT_PATH = os.path.join(BASE_DIR, "data", "fundamentals_universe.json")


def _load_mf_ownership() -> Dict[str, Dict[str, Any]]:
    mf_map: Dict[str, Dict[str, Any]] = {}
    if not os.path.exists(HDFC_PATH):
        return mf_map
    try:
        data = json.load(open(HDFC_PATH, "r", encoding="utf-8"))
        schemes = data.get("schemes") or []
        for sch in schemes:
            sname = sch.get("schemeName") or sch.get("name") or ""
            for h in (sch.get("holdings") or []):
                sym = str(h.get("symbol") or "").strip().upper()
                if not sym:
                    continue
                pct = float(h.get("pctNav") or h.get("weightPct") or 0.0)
                rec = mf_map.setdefault(sym, {"mfSchemesCount": 0, "mfMaxPct": 0.0, "mfSchemes": []})
                rec["mfSchemesCount"] += 1
                rec["mfMaxPct"] = max(rec["mfMaxPct"], round(pct, 2))
                if len(rec["mfSchemes"]) < 5 and sname:
                    rec["mfSchemes"].append(sname)
    except Exception as e:
        print(f"[Fundamentals] MF ownership load warn: {e}")
    return mf_map


def _score_fundamentals(f: Dict[str, Any]) -> Dict[str, Any]:
    """Compute institutional Fundamental Quality Score (0-100) + Long/Short suitability."""
    score = 40.0  # neutral base when metrics missing
    known = 0

    roe = f.get("roePct")
    if roe is not None:
        known += 1
        if roe >= 20.0:
            score += 18.0
        elif roe >= 15.0:
            score += 13.0
        elif roe >= 10.0:
            score += 6.0
        elif roe < 0.0:
            score -= 18.0

    eg = f.get("earningsGrowthPct")
    if eg is not None:
        known += 1
        if eg >= 25.0:
            score += 16.0
        elif eg >= 12.0:
            score += 10.0
        elif eg >= 0.0:
            score += 3.0
        elif eg < -15.0:
            score -= 14.0

    rg = f.get("revenueGrowthPct")
    if rg is not None:
        known += 1
        if rg >= 18.0:
            score += 12.0
        elif rg >= 8.0:
            score += 7.0
        elif rg < -5.0:
            score -= 10.0

    pm = f.get("profitMarginPct")
    if pm is not None:
        known += 1
        if pm >= 15.0:
            score += 8.0
        elif pm >= 8.0:
            score += 4.0
        elif pm < 0.0:
            score -= 14.0

    de = f.get("debtToEquity")
    if de is not None:
        known += 1
        # yfinance returns debtToEquity as percentage (e.g., 44.3 = 0.44x)
        de_ratio = de / 100.0 if de > 5.0 else de
        if de_ratio <= 0.3:
            score += 8.0
        elif de_ratio <= 0.8:
            score += 4.0
        elif de_ratio > 2.0:
            score -= 12.0

    pe = f.get("pe")
    if pe is not None and pe > 0:
        known += 1
        if 8.0 <= pe <= 35.0:
            score += 6.0
        elif pe > 80.0:
            score -= 8.0
    elif pe is not None and pe < 0:
        score -= 12.0

    mf_cnt = int(f.get("mfSchemesCount") or 0)
    if mf_cnt >= 5:
        score += 6.0
    elif mf_cnt >= 1:
        score += 3.0

    final_score = round(max(0.0, min(100.0, score)), 1)
    tier = "A+" if final_score >= 80 else ("A" if final_score >= 68 else ("B" if final_score >= 52 else "C"))
    return {"fundamentalScore": final_score, "qualityTier": tier, "fundamentalCoverage": known}


def _fetch_one(sym: str, mf_map: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    ticker = f"{sym}.NS"
    info: Dict[str, Any] = {}
    try:
        info = yf.Ticker(ticker).info or {}
    except Exception:
        info = {}

    def _pct(val):
        return round(float(val) * 100.0, 2) if isinstance(val, (int, float)) else None

    def _num(val):
        return round(float(val), 2) if isinstance(val, (int, float)) else None

    mcap = info.get("marketCap")
    mcap_cr = round(float(mcap) / 1e7, 1) if isinstance(mcap, (int, float)) and mcap > 0 else None
    de_raw = _num(info.get("debtToEquity"))
    de_x = round(de_raw / 100.0, 2) if de_raw is not None else None

    mf = mf_map.get(sym, {})
    rec = {
        "symbol": sym,
        "name": info.get("shortName") or info.get("longName") or sym,
        "sector": info.get("sector") or "",
        "industry": info.get("industry") or "",
        "marketCapCr": mcap_cr,
        "pe": _num(info.get("trailingPE")),
        "forwardPE": _num(info.get("forwardPE")),
        "pb": _num(info.get("priceToBook")),
        "roePct": _pct(info.get("returnOnEquity")),
        "roaPct": _pct(info.get("returnOnAssets")),
        "profitMarginPct": _pct(info.get("profitMargins")),
        "operatingMarginPct": _pct(info.get("operatingMargins")),
        "revenueGrowthPct": _pct(info.get("revenueGrowth")),
        "earningsGrowthPct": _pct(info.get("earningsGrowth")),
        "debtToEquity": de_x,
        "dividendYieldPct": _pct(info.get("dividendYield")),
        "promoterPct": _pct(info.get("heldPercentInsiders")),
        "instPct": _pct(info.get("heldPercentInstitutions")),
        "mfSchemesCount": int(mf.get("mfSchemesCount") or 0),
        "mfMaxPct": float(mf.get("mfMaxPct") or 0.0),
    }
    rec.update(_score_fundamentals(rec))
    return rec


def main():
    t0 = time.time()
    u = json.load(open(UNIVERSE_PATH, "r", encoding="utf-8"))
    symbols = [str(s["symbol"]).strip().upper() for s in (u.get("stocks") or []) if s.get("symbol")]
    mf_map = _load_mf_ownership()
    print(f"[Fundamentals] Fetching fundamentals for {len(symbols)} NSE symbols (24 workers)...")

    existing: Dict[str, Any] = {}
    if os.path.exists(OUT_PATH):
        try:
            existing = (json.load(open(OUT_PATH, "r", encoding="utf-8")).get("bySymbol") or {})
        except Exception:
            existing = {}

    results: Dict[str, Any] = dict(existing)
    todo = [s for s in symbols if s not in results or not results[s].get("fundamentalCoverage")]
    print(f"[Fundamentals] Cached: {len(results)}, To fetch: {len(todo)}")

    done = 0
    with ThreadPoolExecutor(max_workers=24) as pool:
        futs = {pool.submit(_fetch_one, s, mf_map): s for s in todo}
        for fut in as_completed(futs):
            sym = futs[fut]
            try:
                results[sym] = fut.result()
            except Exception:
                pass
            done += 1
            if done % 100 == 0 or done == len(todo):
                print(f"  Progress: {done}/{len(todo)} ({time.time() - t0:.1f}s)")

    payload = {
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "count": len(results),
        "bySymbol": results,
    }
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=1)
    print(f"[Fundamentals] Saved {len(results)} symbols to {OUT_PATH} in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
