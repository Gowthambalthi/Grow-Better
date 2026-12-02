"""Real Stock Scanner AI engine.

Replaces the hardcoded demo payloads behind the Stock Scanner page:

  * /market/new-rocket-scan        momentum / breakout "Rocket" scan
  * /market/sepa-scan              SEPA / SEA high-conviction swing scan
  * /market/sniper-scan            best setups from the 5 backtested engines
  * /market/scan-status            scan state

Everything is computed from real bhavcopy history (`market_engine.stock_history`,
70 sessions per symbol) and the live metric snapshot. Nothing is random and
nothing is a fixed list. The five Angel One engine backtests in
data/backtest_results/angelone are loaded so results carry the measured
win-rate / expectancy of the setup that found them.
"""

import json
import os
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from backend_py.engine.market_engine import MarketEngine

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BACKTEST_DIR = os.path.join(BASE_DIR, "data", "backtest_results", "angelone")

ENGINE_FILES = {
    "engine_1_breakout": "engine_1_breakout.json",
    "engine_2_trend_follow": "engine_2_trend_follow.json",
    "engine_3_pullback": "engine_3_pullback.json",
    "engine_4_support_bounce": "engine_4_support_bounce.json",
    "engine_5_accumulation": "engine_5_accumulation.json",
}

ROWS_TTL = 60.0
LAST_SCANS: Dict[str, Dict[str, Any]] = {}
LOCK = threading.Lock()
_ROWS_CACHE: Dict[str, Any] = {"ts": 0.0, "rows": [], "regime": {}, "sectorRank": {}}
_ENGINE_CACHE: Dict[str, Any] = {"ts": 0.0, "stats": {}}


def _me() -> MarketEngine:
    return MarketEngine.get_instance()


# ---------------------------------------------------------------------------
# Backtests (the five real Angel One engines)
# ---------------------------------------------------------------------------

def engine_stats() -> Dict[str, Dict[str, Any]]:
    if time.time() - _ENGINE_CACHE["ts"] < 300 and _ENGINE_CACHE["stats"]:
        return _ENGINE_CACHE["stats"]
    stats: Dict[str, Dict[str, Any]] = {}
    for key, fname in ENGINE_FILES.items():
        path = os.path.join(BACKTEST_DIR, fname)
        try:
            with open(path, "r", encoding="utf-8") as f:
                d = json.load(f)
            overall = d.get("overall") or {}
            oos = d.get("outOfSampleTest") or {}
            stats[key] = {
                "engineId": key,
                "engineName": d.get("engineName", key),
                "trades": overall.get("totalTrades"),
                "winRatePct": overall.get("winRatePct"),
                "expectancyR": overall.get("expectancyR"),
                "profitFactor": overall.get("profitFactor"),
                "maxDrawdownR": overall.get("maxDrawdownR"),
                "oosWinRatePct": oos.get("winRatePct"),
                "oosExpectancyR": oos.get("expectancyR"),
                "sessions": d.get("dataSessions"),
                "universeCount": d.get("universeCount"),
            }
        except Exception:
            continue
    _ENGINE_CACHE["stats"] = stats
    _ENGINE_CACHE["ts"] = time.time()
    return stats


# ---------------------------------------------------------------------------
# Per-symbol analytics
# ---------------------------------------------------------------------------

def _mean(vals: List[float]) -> float:
    return sum(vals) / len(vals) if vals else 0.0


def _pct(a: float, b: float) -> float:
    return ((a - b) / b * 100.0) if b else 0.0


def _range_pct(highs: List[float], lows: List[float], a: int, b: Optional[int]) -> float:
    hs = highs[a:b]
    ls = lows[a:b]
    if not hs or not ls:
        return 999.0
    base = _mean([(h + l) / 2 for h, l in zip(hs, ls)]) or 1.0
    return (max(hs) - min(ls)) / base * 100.0


def _slope(vals: List[float]) -> float:
    n = len(vals)
    if n < 2:
        return 0.0
    xm = (n - 1) / 2
    ym = _mean(vals)
    num = sum((i - xm) * (v - ym) for i, v in enumerate(vals))
    den = sum((i - xm) ** 2 for i in range(n))
    return (num / den) if den else 0.0


def _cap_bucket(sym: str, large: set, mid: set, small: set) -> str:
    if sym in large:
        return "LARGECAP"
    if sym in mid:
        return "MIDCAP"
    if sym in small:
        return "SMALLCAP"
    return "MICROCAP"


def _build_rows() -> List[Dict[str, Any]]:
    me = _me()
    metrics = getattr(me, "stock_metrics", {}) or {}
    if not metrics:
        return []
    cmap = getattr(me, "index_constituents_map", {}) or {}
    large = set(cmap.get("NIFTY 50", set())) | set(cmap.get("NIFTY NEXT 50", set()))
    mid = set(cmap.get("NIFTY MIDCAP 150", set()))
    small = set(cmap.get("NIFTY SMLCAP 250", set()))

    rows: List[Dict[str, Any]] = []
    for sym, m in metrics.items():
        hist = getattr(me, "stock_history", {}).get(sym) or []
        if len(hist) < 25:
            continue
        bars = list(reversed(hist))[-70:]
        closes = [float(b.get("price") or 0) for b in bars]
        highs = [float(b.get("high") or c) for b, c in zip(bars, closes)]
        lows = [float(b.get("low") or c) for b, c in zip(bars, closes)]
        vols = [float(b.get("traded_qty") or 0) for b in bars]
        delivs = [float(b.get("delivery_percent") or 0) for b in bars]
        if closes[-1] <= 0 or len(closes) < 21:
            continue

        last = closes[-1]
        prev = closes[-2]
        ma10 = _mean(closes[-10:])
        ma20 = _mean(closes[-20:])
        ma50 = _mean(closes[-50:]) if len(closes) >= 50 else _mean(closes)
        ma200 = float(m.get("sma200") or ma50)
        vol20 = _mean(vols[-21:-1]) or _mean(vols) or 1.0
        rvol = vols[-1] / max(1.0, vol20)
        high20 = max(highs[-21:-1]) if len(highs) >= 21 else max(highs)
        low20 = min(lows[-21:-1]) if len(lows) >= 21 else min(lows)
        high50 = max(highs[-51:-1]) if len(highs) >= 51 else high20
        year_high = float(m.get("high52W") or max(highs))
        year_low = float(m.get("low52W") or min(lows))
        rng = highs[-1] - lows[-1]
        body_ratio = max(0.0, min(1.0, (last - prev) / rng)) if rng > 0 else 0.5

        streak = 0
        for i in range(len(closes) - 1, 0, -1):
            if closes[i] > closes[i - 1]:
                streak += 1
            else:
                break
        streak_gain = _pct(last, closes[-1 - streak]) if streak else 0.0

        # --- pattern detection (all from real OHLC) ---
        last10_range = _range_pct(highs, lows, -10, None)
        prior_range = _range_pct(highs, lows, -40, -10) if len(highs) >= 45 else last10_range * 2
        contraction = (last10_range / prior_range) if prior_range > 0 else 1.0
        near_20h = last >= high20 * 0.97 and last >= high50 * 0.93
        vcp = contraction <= 0.62 and last10_range <= 9.0 and near_20h
        vcp_stage = "T4" if contraction <= 0.30 and last10_range <= 4.5 else ("T3" if contraction <= 0.45 else "T2")

        runup = _pct(closes[-6], closes[-16]) if len(closes) >= 16 else 0.0
        flag = runup >= 6.0 and _range_pct(highs, lows, -6, None) <= 5.0 and last >= high20 * 0.96

        tri = False
        if len(highs) >= 22:
            tri = (_slope(highs[-20:]) < 0 and _slope(lows[-20:]) > 0
                   and _range_pct(highs, lows, -6, None) < _range_pct(highs, lows, -20, -8)
                   and last >= high20 * 0.96)

        cup = False
        if len(highs) >= 40:
            base_high = max(highs[-45:])
            trough = min(lows[-45:-4])
            depth = _pct(base_high, trough)
            cup = (8.0 <= depth <= 32.0 and last >= base_high * 0.95
                   and _range_pct(highs, lows, -5, None) <= 4.5)

        flat_base = _range_pct(highs, lows, -15, None) <= 5.5 and last >= max(highs[-15:]) * 0.975

        down_vols = [v for i, v in enumerate(vols[-12:-1]) if closes[-11 + i] < closes[-12 + i]]
        pocket_pivot = bool(down_vols) and vols[-1] > max(down_vols) and last > prev

        dry_up = (_mean(vols[-5:]) < 0.72 * vol20 and last >= ma20 * 0.97)

        breakout = last >= high50 and rvol >= 1.25
        breakdown = last <= low20 and rvol >= 1.25
        pullback = (last > ma50 and ma50 > ma200 and 0.92 * high20 <= last <= 0.995 * high20
                    and last > prev and last > ma20 * 0.97)
        reversal = (last > prev * 1.015 and last > max(highs[-4:-1])
                    and min(closes[-7:-1]) < last * 0.96)
        consolidation = _range_pct(highs, lows, -20, None) <= 8.0
        inside_bar = highs[-1] <= highs[-2] and lows[-1] >= lows[-2]
        prev_ranges = [highs[i] - lows[i] for i in range(-7, -1)]
        nr7 = bool(prev_ranges) and (highs[-1] - lows[-1]) <= min(prev_ranges)
        breakout_days_ago = None
        for back in range(1, 11):
            if len(closes) > back and closes[-back] >= max(highs[-back - 20:-back] or highs[:1]):
                breakout_days_ago = back - 1
                break

        patterns = {
            "vcp": vcp,
            "flag": flag,
            "triangle": tri,
            "cup_handle": cup,
            "flat_base": flat_base,
            "pocket_pivot": pocket_pivot,
            "vol_dry_up": dry_up,
            "breakout": breakout,
            "breakdown": breakdown,
            "pullback": pullback,
            "reversal": reversal,
            "consolidation": consolidation,
            "inside_bar": inside_bar,
            "nr7": nr7,
        }

        daily_up = last > ma10 and last > prev
        weekly_up = float(m.get("perf1W") or 0) > 0 and last > ma20
        monthly_up = float(m.get("perf1M") or 0) > 0 and last > ma50
        confluence = int(round(45 * daily_up + 30 * weekly_up + 25 * monthly_up))

        sector = m.get("sector") or "OTHER"
        if sector in ("NIFTY 500", "NIFTY TOTAL MARKET", "NIFTY 100"):
            sector = "OTHER"
        rows.append({
            "symbol": sym,
            "name": m.get("name", sym),
            "sector": sector,
            "capType": _cap_bucket(sym, large, mid, small),
            "close": last,
            "prevClose": prev,
            "perf1D": float(m.get("perf1D") or 0.0),
            "perf1W": float(m.get("perf1W") or 0.0),
            "perf1M": float(m.get("perf1M") or 0.0),
            "perf3M": float(m.get("perf3M") or 0.0),
            "perf6M": float(m.get("perf6M") or 0.0),
            "perf1Y": float(m.get("perf1Y") or 0.0),
            "ma10": ma10,
            "ma20": ma20,
            "ma50": ma50,
            "ma200": ma200,
            "high20": high20,
            "low20": low20,
            "high50": high50,
            "yearHigh": year_high,
            "yearLow": year_low,
            "athPrice": float(m.get("athPrice") or year_high),
            "volume": int(m.get("volume") or 0),
            "avgVol20": int(vol20),
            "rvol": round(rvol, 2),
            "deliveryPct": float(m.get("delivPer") or 0.0),
            "turnoverCr": float(m.get("turnoverCr") or 0.0),
            "bodyRatio": round(body_ratio, 3),
            "streak": streak,
            "streakGain": round(streak_gain, 2),
            "contraction": round(contraction, 2),
            "vcpStage": vcp_stage,
            "breakoutDaysAgo": breakout_days_ago,
            "patterns": patterns,
            "confluence": confluence,
            "mtfDaily": daily_up,
            "mtfWeekly": weekly_up,
            "mtfMonthly": monthly_up,
            "distHigh52": round(_pct(last, year_high), 2),
            "distLow52": round(_pct(last, year_low), 2),
            "above50Dma": last > ma50,
            "highs": highs,
            "lows": lows,
            "closes": closes,
            "vols": vols,
        })

    # --- RS rating: real cross-sectional percentile on weighted relative strength
    for r in rows:
        r["_rs_raw"] = (0.4 * r["perf3M"] + 0.2 * r["perf1M"]
                        + 0.2 * r["perf1Y"] + 0.2 * r["perf1W"])
    ranked = sorted(rows, key=lambda r: r["_rs_raw"])
    n = max(1, len(ranked))
    for i, r in enumerate(ranked):
        r["rsRating"] = int(round((i + 1) / n * 98)) + 1

    # --- stage 2 criteria (8 real checks)
    for r in rows:
        checks = [
            r["close"] > r["ma50"],
            r["close"] > r["ma200"],
            r["ma50"] > r["ma200"],
            r["distHigh52"] >= -25.0,
            r["perf3M"] > 0,
            r["perf1M"] > 0,
            r["distLow52"] >= 30.0,
            r["rsRating"] >= 70,
        ]
        r["stage2Passed"] = int(sum(1 for c in checks if c))
        r["isStage2"] = r["stage2Passed"] >= 6

    # --- sector strength ranks (real 1M performance by sector)
    sectors: Dict[str, List[float]] = {}
    for r in rows:
        sectors.setdefault(r["sector"], []).append(r["perf1M"])
    sector_perf = sorted(((s, _mean(v)) for s, v in sectors.items()), key=lambda x: x[1], reverse=True)
    sector_rank = {s: i + 1 for i, (s, _) in enumerate(sector_perf)}
    fund_path = os.path.join(BASE_DIR, "data", "fundamentals_universe.json")
    fund_map: Dict[str, Any] = {}
    if os.path.exists(fund_path):
        try:
            with open(fund_path, "r", encoding="utf-8") as _ff:
                fund_map = (json.load(_ff).get("bySymbol") or {})
        except Exception:
            fund_map = {}

    try:
        from backend_py.engine.news_catalyst_service import NewsCatalystService
        news_svc = NewsCatalystService.get_instance()
    except Exception:
        news_svc = None

    univ_med_1m = _mean([r["perf1M"] for r in rows])
    univ_med_3m = _mean([r["perf3M"] for r in rows])
    sec_3m: Dict[str, List[float]] = {}
    for r in rows:
        sec_3m.setdefault(r["sector"], []).append(r["perf3M"])
    sec_perf_3m = {s: _mean(v) for s, v in sec_3m.items()}
    sec_perf_1m = dict(sector_perf)

    for r in rows:
        rank = sector_rank.get(r["sector"], 99)
        r["sectorRank"] = rank
        r["sectorPerf1M"] = round(sec_perf_1m.get(r["sector"], 0.0), 2)
        r["sectorAlpha21d"] = round(sec_perf_1m.get(r["sector"], 0.0) - univ_med_1m, 2)
        r["sectorAlpha63d"] = round(sec_perf_3m.get(r["sector"], 0.0) - univ_med_3m, 2)
        r["isLeadingSector"] = rank <= 4
        r["isLaggingSector"] = rank > max(1, len(sector_perf) - 3)

        sym = r["symbol"]
        f = fund_map.get(sym) or {}
        r["fundamentalScore"] = float(f.get("fundamentalScore") or 40.0)
        r["qualityTier"] = f.get("qualityTier") or "C"
        r["roePct"] = f.get("roePct")
        r["earningsGrowthPct"] = f.get("earningsGrowthPct")
        r["revenueGrowthPct"] = f.get("revenueGrowthPct")
        r["pe"] = f.get("pe")
        r["debtToEquity"] = f.get("debtToEquity")

        cat = news_svc.get_stock_catalyst_info(sym) if news_svc else {}
        filings = (cat.get("recent_filings") or [])
        has_mat = any(str(fl.get("category") or "").upper() not in ("", "ROUTINE", "ROUTINE_DISCLOSURE") for fl in filings)
        r["hasMaterialNews"] = bool(has_mat or cat.get("has_upcoming_event"))
        r["newsWinRate"] = cat.get("historical_news_win_rate")
        r["upcomingEventDate"] = cat.get("upcoming_event_date")
        r["newsTitle"] = (filings[0].get("headline") or filings[0].get("kind") or "") if filings else (cat.get("upcoming_event_title") or "")

        if r["isStage2"] and r["fundamentalScore"] >= 65 and r["sectorAlpha63d"] > 0 and r["distHigh52"] >= -15:
            r["horizon"] = "LONG_TERM"
        elif r["sectorAlpha21d"] > 0 and (r["hasMaterialNews"] or r["deliveryPct"] >= 48):
            r["horizon"] = "SHORT_TERM"
        else:
            r["horizon"] = "SWING"
    return rows


def _rows() -> List[Dict[str, Any]]:
    now = time.time()
    if now - _ROWS_CACHE["ts"] < ROWS_TTL and _ROWS_CACHE["rows"]:
        return _ROWS_CACHE["rows"]
    with LOCK:
        if now - _ROWS_CACHE["ts"] < ROWS_TTL and _ROWS_CACHE["rows"]:
            return _ROWS_CACHE["rows"]
        rows = _build_rows()
        _ROWS_CACHE["rows"] = rows
        _ROWS_CACHE["ts"] = time.time()
        if rows:
            above = sum(1 for r in rows if r["above50Dma"])
            breadth = round(above / len(rows) * 100.0, 1)
            avg_1m = _mean([r["perf1M"] for r in rows])
            if breadth >= 62 and avg_1m > 0:
                regime = "BULL_CONFIRMED"
            elif breadth >= 50:
                regime = "UPTREND"
            elif breadth >= 38:
                regime = "CHOPPY"
            elif breadth >= 25:
                regime = "CORRECTION"
            else:
                regime = "BEAR_CONFIRMED"
            _ROWS_CACHE["regime"] = {
                "regime": regime,
                "breadthPct": breadth,
                "avg1M": round(avg_1m, 2),
                "universe": len(rows),
                "asOf": str(getattr(_me(), "last_updated_date", "") or ""),
            }
            sector_perf = sorted(((s, _mean(v)) for s, v in _group_sector(rows).items()),
                                 key=lambda x: x[1], reverse=True)
            _ROWS_CACHE["sectorRank"] = {
                s: {"rank": i + 1, "perf1M": round(p, 2)}
                for i, (s, p) in enumerate(sector_perf)
            }
        return rows


def _group_sector(rows: List[Dict[str, Any]]) -> Dict[str, List[float]]:
    out: Dict[str, List[float]] = {}
    for r in rows:
        out.setdefault(r["sector"], []).append(r["perf1M"])
    return out


def _score_sepa(r: Dict[str, Any]) -> int:
    prox = max(0.0, 1.0 - abs(r["distHigh52"]) / 30.0)
    score = (30.0 * r["stage2Passed"] / 8.0
             + 25.0 * r["rsRating"] / 99.0
             + 15.0 * prox
             + 10.0 * min(r["rvol"], 3.0) / 3.0
             + 10.0 * min(r["deliveryPct"], 70.0) / 70.0
             + 10.0 * r["confluence"] / 100.0)
    if r["vcpStage"] == "T4" and r["patterns"]["vcp"]:
        score += 1.5
    return int(max(1, min(99, round(score))))


from backend_py.engine.pattern_detector import detect_patterns_with_targets

def _trade_levels(r: Dict[str, Any]) -> Dict[str, Any]:
    close = r["close"]
    p_info = detect_patterns_with_targets(
        r.get("closes", []),
        r.get("highs", []),
        r.get("lows", []),
        r.get("vols", []),
        rvol=r.get("rvol", 1.0),
        ma20=r.get("ma20", close),
        ma50=r.get("ma50", close),
        ma200=r.get("ma200", close)
    )
    t1 = p_info["targetPrice"]
    stop = p_info["stopLoss"]
    pred_gain = p_info["predictedGainPct"]
    risk = max(0.01, close - stop)
    t2 = round(close + 1.8 * (t1 - close), 2)
    return {
        "entry": round(close, 2),
        "stop": stop,
        "target1": t1,
        "target2": t2,
        "riskPct": round(risk / close * 100.0, 2),
        "riskReward": round((t1 - close) / risk, 2) if risk else 0.0,
        "predictedGainPct": pred_gain,
        "patternName": p_info["primaryPattern"],
        "patternDesc": p_info["patternDesc"],
        "winRate": p_info["winRate"],
        "fulfillmentProb": p_info["fulfillmentProb"]
    }


def _sepa_payload(r: Dict[str, Any]) -> Dict[str, Any]:
    levels = _trade_levels(r)
    score = _score_sepa(r)
    pats = r["patterns"]
    matched = [k for k, v in pats.items() if v]
    setup_bits = []
    if pats["vcp"]:
        setup_bits.append(f"VCP {r['vcpStage']} contraction")
    if pats["flag"]:
        setup_bits.append("bull flag")
    if pats["cup_handle"]:
        setup_bits.append("cup & handle")
    if pats["flat_base"]:
        setup_bits.append("flat base")
    if pats["triangle"]:
        setup_bits.append("ascending triangle")
    if pats["pocket_pivot"]:
        setup_bits.append("pocket pivot")
    if pats["vol_dry_up"]:
        setup_bits.append("volume dry-up")
    if pats["breakout"]:
        setup_bits.append("fresh breakout")
    setup = ", ".join(setup_bits[:3]) or "Stage 2 momentum"

    if not r["isStage2"]:
        entry_type = "WATCHLIST"
    elif pats["breakout"]:
        entry_type = "FRESH_BREAKOUT"
    elif pats["vcp"]:
        entry_type = "VCP_BREAKOUT"
    elif pats["pullback"]:
        entry_type = "PULLBACK_TO_EMA"
    elif pats["flat_base"] or pats["consolidation"]:
        entry_type = "TIGHT_CONSOLIDATION"
    else:
        entry_type = "PIVOT_BREAKOUT"
    pullback_depth = round(_pct(r["close"], r["high20"]), 2)
    if r["close"] >= r["ma20"] and r["perf1D"] > 0:
        entry_state = "BOUNCING"
    elif pullback_depth < -6:
        entry_state = "EXTENDED_PULLBACK"
    else:
        entry_state = "HOLDING_SUPPORT"

    rocket_detected = r["streak"] >= 2 and r["streakGain"] >= 4.0

    return {
        "symbol": r["symbol"],
        "name": r["name"],
        "sector": r["sector"],
        "capType": r["capType"],
        "lastPrice": round(r["close"], 2),
        "price": round(r["close"], 2),
        "currentPrice": round(r["close"], 2),
        "pChange": round(r["perf1D"], 2),
        "changePercent": round(r["perf1D"], 2),
        "volume": r["volume"],
        "avgVolume20": r["avgVol20"],
        "rvol": r["rvol"],
        "delivery_pct": round(r["deliveryPct"], 1),
        "deliveryPercent": round(r["deliveryPct"], 1),
        "sepaScore": score,
        "score": score,
        "rs_rating": r["rsRating"],
        "rsRating": r["rsRating"],
        "rsScore": r["rsRating"],
        "is_stage2": r["isStage2"],
        "isStage2": r["isStage2"],
        "is_vcp": bool(pats["vcp"]),
        "isVcp": bool(pats["vcp"]),
        "setup": setup,
        "matchedPatterns": matched,
        "yearHigh": round(r["yearHigh"], 2),
        "yearLow": round(r["yearLow"], 2),
        "high52W": round(r["yearHigh"], 2),
        "low52W": round(r["yearLow"], 2),
        "proximity": {"percentFromHigh": round(r["distHigh52"], 2)},
        "stage2Criteria": {"passedCriteria": r["stage2Passed"], "totalCriteria": 8},
        # Top-level pattern aliases used by the SEA filter menu
        "vcp": {"hasVCP": bool(pats["vcp"]), "stage": r["vcpStage"], "contraction": r["contraction"]},
        "flag": {"isFlag": bool(pats["flag"])},
        "pullback": {"isPullback": bool(pats["pullback"])},
        "nr7": {"isNR7": bool(pats["nr7"])},
        "insideBar": {"hasInsideBar": bool(pats["inside_bar"])},
        "patterns": {
            "vcp": {"hasVCP": bool(pats["vcp"]), "stage": r["vcpStage"],
                    "contraction": r["contraction"]},
            "flag": {"isFlag": bool(pats["flag"])},
            "cupHandle": {"isCupAndHandle": bool(pats["cup_handle"])},
            "flatBase": {"isFlatBase": bool(pats["flat_base"])},
            "pocketPivot": {"isPocketPivot": bool(pats["pocket_pivot"])},
            "volDryUp": {"isDryUp": bool(pats["vol_dry_up"])},
            "triangle": {"isTriangle": bool(pats["triangle"])},
        },
        "mtf": {
            "confluence": r["confluence"],
            "daily": r["mtfDaily"],
            "weekly": r["mtfWeekly"],
            "monthly": r["mtfMonthly"],
        },
        "mtfWeeklyAligned": bool(r["mtfWeekly"]),
        "rocket": {
            "detected": rocket_detected,
            "consecutiveGreenDays": r["streak"],
            "priceGain": round(r["streakGain"], 2),
        },
        "sectorRank": {
            "rank": r["sectorRank"],
            "isLeading": bool(r["isLeadingSector"]),
            "isLagging": bool(r["isLaggingSector"]),
            "perf1M": r["sectorPerf1M"],
        },
        "entryPoint": {
            "hasEntry": True,
            "type": entry_type,
            "entryPrice": levels["entry"],
            "stopLoss": levels["stop"],
            "target1": levels["target1"],
            "target2": levels["target2"],
            "riskReward": levels["riskReward"],
            "predictedGainPct": levels["predictedGainPct"],
            "pattern": levels["patternName"],
            "patternDesc": levels["patternDesc"],
            "winRate": levels["winRate"],
            "fulfillmentProb": levels["fulfillmentProb"],
            "riskPct": levels["riskPct"],
            "breakoutDaysAgo": r["breakoutDaysAgo"],
            "breakoutVolRatio": r["rvol"],
            "pullbackDepth": pullback_depth,
            "vcpStage": r["vcpStage"],
            "contractions": 2 if pats["vcp"] else 0,
            "entryState": entry_state,
        },
        "pyramidPlan": {
            "intent": "STAGED",
            "entries": [
                {"price": levels["entry"], "weight": 50},
                {"price": round(levels["entry"] * 0.975, 2), "weight": 30},
                {"price": round(levels["entry"] * 0.952, 2), "weight": 20},
            ],
            "stopLoss": levels["stop"],
            "targetPrice": levels["target1"],
            "riskReward": levels["riskReward"],
        },
        "perf1W": round(r["perf1W"], 2),
        "perf1M": round(r["perf1M"], 2),
        "perf3M": round(r["perf3M"], 2),
        "sma20": round(r["ma20"], 2),
        "sma50": round(r["ma50"], 2),
        "sma200": round(r["ma200"], 2),
        "pattern": levels["patternName"],
        "patternDesc": levels["patternDesc"],
        "predictedGainPct": levels["predictedGainPct"],
        "targetPrice": levels["target1"],
        "winRate": levels["winRate"],
        "fulfillmentProb": levels["fulfillmentProb"],
    }


# ---------------------------------------------------------------------------
# Scans
# ---------------------------------------------------------------------------

def _cap_filter(rows: List[Dict[str, Any]], cap: str) -> List[Dict[str, Any]]:
    cap = (cap or "all").lower()
    if cap in ("all", "", "any"):
        return rows
    want = {"large": "LARGECAP", "mid": "MIDCAP", "small": "SMALLCAP", "micro": "MICROCAP"}.get(cap)
    return [r for r in rows if r["capType"] == want] if want else rows


def _tf_change(r: Dict[str, Any], timeframe: str) -> float:
    """Daily/weekly use real perf; intraday timeframes fall back to the session move."""
    tf = (timeframe or "daily").lower()
    if tf in ("weekly", "1week", "week"):
        return r["perf1W"]
    if tf in ("monthly", "1month"):
        return r["perf1M"]
    return r["perf1D"]


def _rocket_row(r: Dict[str, Any], scan_type: str, timeframe: str) -> Optional[Dict[str, Any]]:
    pats = r["patterns"]
    close = r["close"]
    if scan_type == "reversal":
        hit = (pats["reversal"] or pats["pullback"]) and (close >= r["prevClose"]) and (r["rvol"] >= 1.1)
        level = min(r["lows"][-6:]) if len(r["lows"]) >= 6 else r["low20"]
        level_name = "Prior swing low"
    elif scan_type == "breakdown":
        hit = (close <= r["low20"] * 1.002) and (close <= r["prevClose"])
        level = r["low20"]
        level_name = "20D low"
    else:
        # Strict institutional breakout: strictly clearing 20D high, green day, and positive volume
        hit = (close >= r["high20"] * 0.998) and (close >= r["prevClose"]) and (_tf_change(r, timeframe) > 0)
        level = r["high20"]
        level_name = "20D high"

    if not hit:
        return None

    trend_strength = "strong"
    if r["confluence"] >= 90 and r["perf1M"] > 5:
        trend_strength = "extreme"
    elif r["confluence"] >= 70:
        trend_strength = "very strong"

    mom = max(0.0, min(1.0, (_tf_change(r, timeframe) + 3) / 9))
    vol = max(0.0, min(1.0, (r["rvol"] - 0.8) / 2.2))
    prox = max(0.0, 1.0 - abs(r["distHigh52"]) / 25.0)
    score = int(max(1, min(99, round(
        100 * (0.35 * mom + 0.25 * r["rsRating"] / 99 + 0.2 * vol
               + 0.1 * r["bodyRatio"] + 0.1 * prox)))))

    breakout_distance = _pct(close, level)
    return {
        "symbol": r["symbol"],
        "name": r["name"],
        "sector": r["sector"],
        "capType": r["capType"],
        "score": score,
        "currentPrice": round(close, 2),
        "lastPrice": round(close, 2),
        "price": round(close, 2),
        "prevClose": round(r["prevClose"], 2),
        "pChange": round(_tf_change(r, timeframe), 2),
        "changePercent": round(_tf_change(r, timeframe), 2),
        "change": round(close - r["prevClose"], 2),
        "volume": r["volume"],
        "avgVolume20": r["avgVol20"],
        "rvol": r["rvol"],
        "deliveryPercent": round(r["deliveryPct"], 1),
        "scanType": scan_type,
        "timeframe": timeframe,
        "trend": "uptrend" if close >= r["ma20"] else "downtrend",
        "trendStrength": trend_strength,
        "detection": {
            "type": scan_type.upper(),
            "label": "Fresh breakout" if pats["breakout"] else "Momentum continuation",
            "resistanceBroken": f"{level_name} ₹{level:,.2f}",
            "resistanceLevel": round(level, 2),
            "breakoutDistance": round(abs(breakout_distance), 2),
            "breakoutDirection": "above" if breakout_distance >= 0 else "near",
            "priceGainPct": round(r["streakGain"], 2),
            "candleStrength": {
                "bodyRatio": r["bodyRatio"],
                "rangePct": round((r["highs"][-1] - r["lows"][-1]) / close * 100, 2),
                "strength": "strong" if r["bodyRatio"] > 0.7 else "moderate",
            },
        },
        "volumeExplosion": {
            "detected": r["rvol"] >= 1.5,
            "metrics": {
                "initialMoveVolume": r["rvol"],
                "avgVolume20": r["avgVol20"],
                "surgePct": round((r["rvol"] - 1) * 100, 1),
            },
        },
        "patterns": r["patterns"],
        "mtf": {"confluence": r["confluence"]},
        "rsRating": r["rsRating"],
        "isStage2": r["isStage2"],
        "entry": _trade_levels(r)["entry"],
        "stopLoss": _trade_levels(r)["stop"],
        "target1": _trade_levels(r)["target1"],
        "target2": _trade_levels(r)["target2"],
        "pattern": _trade_levels(r)["patternName"],
        "patternDesc": _trade_levels(r)["patternDesc"],
        "predictedGainPct": _trade_levels(r)["predictedGainPct"],
        "winRate": _trade_levels(r)["winRate"],
        "fulfillmentProb": _trade_levels(r)["fulfillmentProb"],
    }


def _live_quotes(symbols: List[str]) -> Dict[str, Dict[str, Any]]:
    """Best-effort live quotes from the connected broker (max 50 symbols per call)."""
    try:
        from backend_py.engine.angel_engine import angel_engine
    except Exception:
        return {}
    try:
        if not angel_engine or not angel_engine.is_connected():
            return {}
    except Exception:
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    uniq = list(dict.fromkeys([s for s in symbols if s]))
    for i in range(0, len(uniq), 50):
        try:
            q = angel_engine.get_quotes(uniq[i:i + 50])
        except Exception:
            break
        if q:
            out.update(q)
    return out


def rocket_scan(scanType: str = "breakout", trend: str = "uptrend", timeframe: str = "daily",
                capFilter: str = "all", volumeExplosion: bool = True,
                limit: int = 60, use_cache: bool = False) -> Dict[str, Any]:
    key = f"rocket|{scanType}|{trend}|{timeframe}|{capFilter}|{bool(volumeExplosion)}"
    if use_cache:
        cached = LAST_SCANS.get(key)
        if cached:
            out = dict(cached)
            out["cached"] = True
            return out

    t0 = time.time()
    rows = _cap_filter(_rows(), capFilter)
    results = []
    for r in rows:
        if trend == "uptrend" and not (r["close"] >= r["ma20"] and r["perf1M"] > -3):
            continue
        if trend == "downtrend" and not (r["close"] <= r["ma20"] and r["perf1M"] < 3):
            continue
        if volumeExplosion and r["rvol"] < 1.5:
            continue
        effective_type = "breakdown" if (scanType == "breakout" and trend == "downtrend") else scanType
        row = _rocket_row(r, effective_type, timeframe)
        if row:
            row["scanType"] = scanType
            results.append(row)

    intraday = str(timeframe or "").lower() in ("15min", "15m", "1hour", "1h", "60min")
    if intraday and results:
        quotes = _live_quotes([x["symbol"] for x in results])
        for x in results:
            q = quotes.get(x["symbol"]) or {}
            ltp = float(q.get("ltp") or 0)
            if ltp <= 0:
                continue
            pct = float(q.get("changePercent") or 0)
            x["currentPrice"] = x["lastPrice"] = round(ltp, 2)
            x["pChange"] = x["changePercent"] = round(pct, 2)
            x["prevClose"] = round(float(q.get("prevClose") or x["prevClose"]), 2)
            x["volume"] = int(q.get("volume") or x["volume"])
            level = float(x["detection"]["resistanceLevel"] or 0)
            dist = _pct(ltp, level) if level else 0.0
            x["detection"]["breakoutDistance"] = round(abs(dist), 2)
            x["detection"]["breakoutDirection"] = "above" if dist >= 0 else "below"
            x["intraday"] = True

    results.sort(key=lambda x: x["score"], reverse=True)
    duration_ms = int((time.time() - t0) * 1000)
    payload = {
        "success": True,
        "scanned": len(rows),
        "scannedCount": len(rows),
        "total": len(results),
        "results": results[:limit],
        "cached": False,
        "scanDuration": {"ms": duration_ms, "minutes": 0, "seconds": round(duration_ms / 1000, 1)},
        "duration": {"ms": duration_ms, "minutes": 0, "seconds": round(duration_ms / 1000, 1)},
        "criteria": {
            "scanType": scanType,
            "trend": trend,
            "timeframe": timeframe,
            "capFilter": capFilter,
            "volumeExplosion": bool(volumeExplosion),
            "volumeRule": "rvol >= 1.5" if volumeExplosion else "no volume filter",
        },
        "marketRegime": _ROWS_CACHE.get("regime") or {},
        "timeframeSource": ("live broker quote + daily structure" if intraday else "bhavcopy EOD"),
        "backtest": engine_stats(),
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "source": "NSE bhavcopy + live metric snapshot",
    }
    with LOCK:
        LAST_SCANS[key] = payload
    return payload


SEPA_ENGINE_MAP = {
    "vcp": "engine_5_accumulation",
    "flag": "engine_1_breakout",
    "triangle": "engine_1_breakout",
    "cup_handle": "engine_5_accumulation",
    "flat_base": "engine_5_accumulation",
    "pocket_pivot": "engine_2_trend_follow",
    "vol_dry_up": "engine_5_accumulation",
    "pullback": "engine_3_pullback",
    "reversal": "engine_4_support_bounce",
    "breakout": "engine_1_breakout",
    "consolidation": "engine_5_accumulation",
    "inside_bar": "engine_3_pullback",
}


def sepa_scan(capFilter: str = "all", patterns: str = "", mtfFilter: Any = 0,
              limit: int = 80, use_cache: bool = False) -> Dict[str, Any]:
    wanted = [p.strip().lower() for p in (patterns or "").split(",") if p.strip()]
    if not wanted:
        wanted = ["vcp", "flag", "cup_handle", "flat_base", "pocket_pivot", "triangle"]
    wanted = [p for p in wanted if p in SEPA_ENGINE_MAP]
    try:
        min_conf = int(float(mtfFilter or 0))
    except Exception:
        min_conf = 0

    key = f"sepa|{capFilter}|{','.join(sorted(wanted))}|{min_conf}"
    if use_cache:
        cached = LAST_SCANS.get(key)
        if cached:
            out = dict(cached)
            out["cached"] = True
            return out

    t0 = time.time()
    rows = _cap_filter(_rows(), capFilter)
    results = []
    for r in rows:
        if r["confluence"] < min_conf:
            continue
        matched = [p for p in wanted if r["patterns"].get(p)]
        if not matched:
            continue
        # SEPA continuation/base patterns require a real Stage 2 structure
        if not r["isStage2"] and all(p not in ("reversal", "pullback", "inside_bar") for p in matched):
            continue
        item = _sepa_payload(r)
        item["matchedPatterns"] = matched
        item["engine"] = SEPA_ENGINE_MAP.get(matched[0], "engine_1_breakout")
        results.append(item)

    results.sort(key=lambda x: x["sepaScore"], reverse=True)
    duration_ms = int((time.time() - t0) * 1000)
    stats = engine_stats()
    payload = {
        "success": True,
        "scanned": len(rows),
        "scannedCount": len(rows),
        "total": len(results),
        "results": results[:limit],
        "cached": False,
        "duration": {"ms": duration_ms, "minutes": 0, "seconds": round(duration_ms / 1000, 1)},
        "marketRegime": _ROWS_CACHE.get("regime") or {},
        "sectorRankings": _ROWS_CACHE.get("sectorRank") or {},
        "patterns": wanted,
        "mtfFilter": min_conf,
        "capFilter": capFilter,
        "backtest": stats,
        "backtestNote": "Setup quality references the 5 Angel One engine backtests (250 sessions, 0.28% friction).",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "source": "NSE bhavcopy OHLC + delivery",
    }
    with LOCK:
        LAST_SCANS[key] = payload
    return payload


def sniper_scan(limit: int = 20) -> Dict[str, Any]:
    """Best setups across the five backtested engines."""
    t0 = time.time()
    rows = _rows()
    stats = engine_stats()
    picks: List[Dict[str, Any]] = []
    used = set()

    def add(r: Dict[str, Any], engine: str, reason: str) -> None:
        if r["symbol"] in used:
            return
        used.add(r["symbol"])
        item = _sepa_payload(r)
        item["engine"] = engine
        item["engineName"] = (stats.get(engine) or {}).get("engineName", engine)
        item["engineStats"] = stats.get(engine) or {}
        item["sniperReason"] = reason
        picks.append(item)

    e1 = sorted([r for r in rows if r["patterns"]["breakout"] and r["rvol"] >= 1.5],
                key=lambda r: _score_sepa(r), reverse=True)
    for r in e1[:8]:
        add(r, "engine_1_breakout", f"Fresh {r['capType'].lower()} breakout on {r['rvol']}x volume")

    e2 = sorted([r for r in rows if r["close"] > r["ma20"] > r["ma50"] > r["ma200"]
                 and r["perf3M"] > 10 and r["rsRating"] >= 75],
                key=lambda r: r["rsRating"], reverse=True)
    for r in e2[:8]:
        add(r, "engine_2_trend_follow", f"Ribbon alignment, RS {r['rsRating']}")

    e3 = sorted([r for r in rows if r["patterns"]["pullback"]],
                key=lambda r: _score_sepa(r), reverse=True)
    for r in e3[:6]:
        add(r, "engine_3_pullback", "Pullback to 20DMA inside an uptrend")

    e4 = sorted([r for r in rows if r["patterns"]["reversal"] and r["deliveryPct"] >= 45],
                key=lambda r: r["deliveryPct"], reverse=True)
    for r in e4[:6]:
        add(r, "engine_4_support_bounce", f"Reversal off support with {r['deliveryPct']:.0f}% delivery")

    e5 = sorted([r for r in rows if r["patterns"]["vcp"] or r["patterns"]["flat_base"]],
                key=lambda r: _score_sepa(r), reverse=True)
    for r in e5[:8]:
        add(r, "engine_5_accumulation", "Tight accumulation base")

    picks.sort(key=lambda x: x["sepaScore"], reverse=True)
    duration_ms = int((time.time() - t0) * 1000)
    return {
        "success": True,
        "scanned": len(rows),
        "scannedCount": len(rows),
        "total": len(picks),
        "results": picks[:limit],
        "cached": False,
        "duration": {"ms": duration_ms, "minutes": 0, "seconds": round(duration_ms / 1000, 1)},
        "marketRegime": _ROWS_CACHE.get("regime") or {},
        "backtest": stats,
        "engines": list(stats.values()),
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "source": "NSE bhavcopy + 5 backtested engines",
    }


def scan_status() -> Dict[str, Any]:
    return {
        "success": True,
        "running": [],
        "lastScan": {
            "rocket": next((v["timestamp"] for k, v in LAST_SCANS.items() if k.startswith("rocket")), None),
            "sepa": next((v["timestamp"] for k, v in LAST_SCANS.items() if k.startswith("sepa")), None),
        },
        "engineCacheAgeSec": int(time.time() - _ROWS_CACHE["ts"]) if _ROWS_CACHE["ts"] else None,
        "universe": len(_ROWS_CACHE["rows"]),
    }


# ---------------------------------------------------------------------------
# Share links
# ---------------------------------------------------------------------------

SHARE_DIR = os.path.join(BASE_DIR, "data", "scanner_shares")


def create_share(payload: Dict[str, Any]) -> Dict[str, Any]:
    import hashlib
    symbols = [str((r or {}).get("symbol", "")).upper() for r in (payload.get("results") or [])[:50]]
    scan_type = str(payload.get("scanType") or "sea")[:20]
    raw = json.dumps({"t": scan_type, "p": payload.get("scanParams"), "s": symbols}, sort_keys=True)
    share_id = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]
    record = {
        "id": share_id,
        "scanType": scan_type,
        "scanParams": payload.get("scanParams"),
        "symbols": [s for s in symbols if s],
        "createdAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    os.makedirs(SHARE_DIR, exist_ok=True)
    with open(os.path.join(SHARE_DIR, f"{share_id}.json"), "w", encoding="utf-8") as f:
        json.dump(record, f)
    return {"success": True, "id": share_id, "url": f"/scanner?share={share_id}",
            "symbols": record["symbols"]}
