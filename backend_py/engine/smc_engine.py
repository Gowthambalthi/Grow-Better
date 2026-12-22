"""
Smart Money Concepts (SMC) & Plain-Language Stock Research Note Engine.
Computes real BOS / CHoCH, Order Blocks, Fair-Value Gaps (FVGs), S/R Zones,
Liquidity Levels / Sweeps, and plain-English Research Notes for NSE stocks.
"""
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd


def _atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["close"].shift(1)
    tr = pd.concat(
        [df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1.0 / n, adjust=False).mean()


def _ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def _rsi(s: pd.Series, n: int = 14) -> pd.Series:
    d = s.diff()
    up = d.clip(lower=0).ewm(alpha=1.0 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1.0 / n, adjust=False).mean()
    return 100.0 - 100.0 / (1.0 + up / dn.replace(0, np.nan))


def _ts_epoch(ts_val: Any) -> int:
    try:
        if isinstance(ts_val, (int, float)):
            return int(ts_val)
        return int(pd.Timestamp(ts_val).timestamp())
    except Exception:
        return 0


def _ts_str(ts_val: Any) -> str:
    try:
        return str(pd.Timestamp(ts_val))[:16]
    except Exception:
        return str(ts_val)


def detect_swings(df: pd.DataFrame, n: int = 3) -> pd.DataFrame:
    h, l = df["high"].values, df["low"].values
    out = []
    for i in range(n, len(df) - n):
        if h[i] == h[i - n : i + n + 1].max():
            out.append((df.index[i], "H", float(h[i]), df.index[i + n]))
        if l[i] == l[i - n : i + n + 1].min():
            out.append((df.index[i], "L", float(l[i]), df.index[i + n]))
    sw = pd.DataFrame(out, columns=["time", "kind", "price", "confirmed_at"])
    if sw.empty:
        sw["label"] = []
        return sw
    labels = []
    last = {"H": None, "L": None}
    for k, p in zip(sw["kind"], sw["price"]):
        prev = last[k]
        if prev is None:
            labels.append(k)
        elif k == "H":
            labels.append("HH" if p > prev else "LH")
        else:
            labels.append("HL" if p > prev else "LL")
        last[k] = p
    sw["label"] = labels
    return sw


def detect_structure_events(df: pd.DataFrame, sw: pd.DataFrame) -> tuple:
    if sw.empty:
        return pd.DataFrame(columns=["time", "type", "dir", "level"]), 0
    events, trend = [], 0
    hi = lo = None
    used_hi = used_lo = None
    sw_s = sw.sort_values("confirmed_at")
    j = 0
    times, closes = df.index, df["close"].values
    for i, t in enumerate(times):
        while j < len(sw_s) and sw_s["confirmed_at"].iloc[j] <= t:
            r = sw_s.iloc[j]
            if r["kind"] == "H":
                hi = r
            else:
                lo = r
            j += 1
        c = float(closes[i])
        if hi is not None and c > hi["price"] and used_hi is not hi["time"]:
            events.append((t, "CHoCH" if trend < 0 else "BOS", "bull", float(hi["price"])))
            trend, used_hi = 1, hi["time"]
        elif lo is not None and c < lo["price"] and used_lo is not lo["time"]:
            events.append((t, "CHoCH" if trend > 0 else "BOS", "bear", float(lo["price"])))
            trend, used_lo = -1, lo["time"]
    return pd.DataFrame(events, columns=["time", "type", "dir", "level"]), trend


def detect_fvgs(df: pd.DataFrame, lookback: int = 250) -> List[Dict[str, Any]]:
    d = df.iloc[-lookback:]
    if len(d) < 3:
        return []
    h, l = d["high"].values, d["low"].values
    out = []
    for i in range(2, len(d)):
        if l[i] > h[i - 2]:
            out.append({"dir": 1, "lo": float(h[i - 2]), "hi": float(l[i]), "i": i})
        elif h[i] < l[i - 2]:
            out.append({"dir": -1, "lo": float(h[i]), "hi": float(l[i - 2]), "i": i})
    for g in out:
        after = slice(g["i"] + 1, len(d))
        lo_after, hi_after = l[after], h[after]
        if g["dir"] > 0:
            g["touched"] = bool((lo_after <= g["hi"]).any()) if len(lo_after) else False
            g["filled"] = bool((lo_after <= g["lo"]).any()) if len(lo_after) else False
        else:
            g["touched"] = bool((hi_after >= g["lo"]).any()) if len(hi_after) else False
            g["filled"] = bool((hi_after >= g["hi"]).any()) if len(hi_after) else False
        g["time"] = d.index[g["i"]]
        g["status"] = "filled" if g["filled"] else ("touched" if g["touched"] else "untouched")
    return out


def detect_order_blocks(df: pd.DataFrame, events: pd.DataFrame, lookback: int = 250) -> List[Dict[str, Any]]:
    d = df.iloc[-lookback:]
    if d.empty or events.empty:
        return []
    o, h, l, c = (d[k].values for k in ("open", "high", "low", "close"))
    idx_map = {t: i for i, t in enumerate(d.index)}
    out = []
    for _, e in events.iterrows():
        k = idx_map.get(e["time"])
        if k is None:
            continue
        s = 1 if e["dir"] == "bull" else -1
        j = None
        for m in range(k - 1, max(k - 15, 0), -1):
            if (c[m] < o[m]) if s > 0 else (c[m] > o[m]):
                j = m
                break
        if j is None:
            continue
        ob = {
            "dir": s,
            "lo": float(l[j]),
            "hi": float(h[j]),
            "time": d.index[j],
            "formed": d.index[k],
            "type": e["type"],
        }
        after = slice(k + 1, len(d))
        if k + 1 < len(d):
            ob["tested"] = bool(((l[after] <= ob["hi"]) if s > 0 else (h[after] >= ob["lo"])).any())
            ob["broken"] = bool(((c[after] < ob["lo"]) if s > 0 else (c[after] > ob["hi"])).any())
        else:
            ob["tested"] = False
            ob["broken"] = False
        out.append(ob)
    return out


def analyze_smc(df: pd.DataFrame, swing_n: int = 3) -> Dict[str, Any]:
    if df is None or len(df) < 25:
        return {"success": False, "error": "Insufficient bars"}
    d = df.copy()
    d["atr"] = _atr(d)
    d["ema50"] = _ema(d["close"], 50)
    d["ema200"] = _ema(d["close"], 200)
    d["rsi"] = _rsi(d["close"])

    sw = detect_swings(d, swing_n)
    ev, trend = detect_structure_events(d, sw)
    last_px = float(d["close"].iloc[-1])
    last_atr = float(d["atr"].iloc[-1]) if pd.notna(d["atr"].iloc[-1]) else 0.0
    last_rsi = float(d["rsi"].iloc[-1]) if pd.notna(d["rsi"].iloc[-1]) else 50.0
    bias = {1: "bullish", -1: "bearish", 0: "neutral"}[trend]

    obs = [x for x in detect_order_blocks(d, ev) if not x["broken"]]
    fvgs = [x for x in detect_fvgs(d) if not x["filled"]]

    def _fmt_zone(z: Dict[str, Any]) -> Dict[str, Any]:
        mid = (z["lo"] + z["hi"]) / 2.0
        dist_pct = ((z["hi"] if last_px > z["hi"] else (z["lo"] if last_px < z["lo"] else last_px)) / max(last_px, 1e-6) - 1.0) * 100.0
        res = {
            "dir": z["dir"],
            "side": "BULL" if z["dir"] > 0 else "BEAR",
            "lo": round(z["lo"], 2),
            "hi": round(z["hi"], 2),
            "mid": round(mid, 2),
            "time": _ts_epoch(z["time"]),
            "time_str": _ts_str(z["time"]),
            "dist_pct": round(dist_pct, 2),
        }
        if "tested" in z:
            res["tested"] = bool(z["tested"])
            res["type"] = z.get("type", "BOS")
        if "status" in z:
            res["status"] = z["status"]
        return res

    obs_near = sorted(obs, key=lambda z: abs((z["lo"] + z["hi"]) / 2.0 - last_px))[:5]
    fvgs_near = sorted(fvgs, key=lambda z: abs((z["lo"] + z["hi"]) / 2.0 - last_px))[:5]

    ev_list = []
    if not ev.empty:
        for _, r in ev.tail(8).iterrows():
            ev_list.append({
                "time": _ts_epoch(r["time"]),
                "time_str": _ts_str(r["time"]),
                "type": str(r["type"]),
                "dir": str(r["dir"]),
                "level": round(float(r["level"]), 2),
            })

    # Liquidity sweeps on recent bars against prior swing highs/lows
    sweeps = []
    if not sw.empty and len(d) >= 5:
        recent_hi = sw[sw["kind"] == "H"].tail(3)
        recent_lo = sw[sw["kind"] == "L"].tail(3)
        tail_bars = d.tail(10)
        for _, sh in recent_hi.iterrows():
            lvl = float(sh["price"])
            hit = tail_bars[(tail_bars["high"] > lvl) & (tail_bars["close"] < lvl)]
            if not hit.empty:
                sweeps.append({
                    "type": "BSL_SWEPT",
                    "side": "BEAR",
                    "level": round(lvl, 2),
                    "time": _ts_epoch(hit.index[-1]),
                    "time_str": _ts_str(hit.index[-1]),
                })
        for _, sl_r in recent_lo.iterrows():
            lvl = float(sl_r["price"])
            hit = tail_bars[(tail_bars["low"] < lvl) & (tail_bars["close"] > lvl)]
            if not hit.empty:
                sweeps.append({
                    "type": "SSL_SWEPT",
                    "side": "BULL",
                    "level": round(lvl, 2),
                    "time": _ts_epoch(hit.index[-1]),
                    "time_str": _ts_str(hit.index[-1]),
                })

    e50 = float(d["ema50"].iloc[-1]) if pd.notna(d["ema50"].iloc[-1]) else last_px
    e200 = float(d["ema200"].iloc[-1]) if pd.notna(d["ema200"].iloc[-1]) else last_px
    trend_regime = "uptrend" if (last_px > e50 > e200) else ("downtrend" if (last_px < e50 < e200) else "range")

    return {
        "success": True,
        "price": round(last_px, 2),
        "bias": bias,
        "atr": round(last_atr, 2),
        "rsi": round(last_rsi, 1),
        "regime": trend_regime,
        "structure_events": ev_list,
        "last_event": ev_list[-1] if ev_list else None,
        "order_blocks": [_fmt_zone(z) for z in obs_near],
        "fvgs": [_fmt_zone(z) for z in fvgs_near],
        "liquidity_sweeps": sweeps[-4:],
        "recent_swings": [
            {"time": _ts_epoch(r["time"]), "label": r["label"], "price": round(float(r["price"]), 2)}
            for _, r in sw.tail(6).iterrows()
        ],
    }


def build_research_note(symbol: str, engine: Any) -> Dict[str, Any]:
    """Builds a plain-language company & technical research note from MarketEngine state."""
    sym = symbol.upper().strip()
    metrics_map = getattr(engine, "stock_metrics", {}) or {}
    st = metrics_map.get(sym)
    if not st:
        return {"success": False, "symbol": sym, "summary": f"No universe metadata found for {sym}."}

    q_live = (getattr(engine, "angel_quotes", {}) or {}).get(sym) or {}
    ltp = float(q_live.get("ltp") or st.get("price") or st.get("currentPrice") or 0.0)
    sector = st.get("sector") or (getattr(engine, "sector_map", {}) or {}).get(sym) or "Broad Market"
    chg_1d = float(q_live.get("changePercent") or st.get("perf1D") or st.get("todayChangePercent") or 0.0)
    p1w = float(st.get("perf1W") or 0.0)
    p1m = float(st.get("perf1M") or 0.0)
    p3m = float(st.get("perf3M") or 0.0)
    rvol = float(st.get("rvol") or 1.0)
    h52 = float(st.get("high52W") or ltp)
    l52 = float(st.get("low52W") or ltp)
    abv50 = bool(st.get("above50Dma"))
    abv200 = bool(st.get("above200Dma", ltp > float(st.get("sma200") or ltp)))
    dist_52h = ((ltp - h52) / h52 * 100.0) if h52 > 0 else 0.0
    dist_52l = ((ltp - l52) / l52 * 100.0) if l52 > 0 else 0.0

    # Sector peers ranked by 1M performance
    peers = [
        {"symbol": psym, **pst}
        for psym, pst in metrics_map.items()
        if psym != sym and (pst.get("sector") or "") == sector
    ]
    peers_sorted = sorted(peers, key=lambda x: float(x.get("perf1M") or 0.0), reverse=True)
    sec_avg_1m = float(np.mean([float(x.get("perf1M") or 0.0) for x in peers])) if peers else 0.0
    rel_1m = p1m - sec_avg_1m

    strengths = []
    risks = []
    if abv50 and abv200:
        strengths.append("Trading above both 50-DMA and 200-DMA (Stage 2 institutional trend).")
    elif abv200:
        strengths.append("Holding above its 200-DMA long-term trend support.")
    else:
        risks.append("Trading below 200-DMA, indicating overhead supply on rallies.")

    if rel_1m >= 2.0:
        strengths.append(f"Outperforming {sector} peers by {rel_1m:+.1f}% over the last month.")
    elif rel_1m <= -2.0:
        risks.append(f"Lagging {sector} sector average by {rel_1m:.1f}% over the last month.")

    if dist_52h >= -8.0:
        strengths.append(f"Within {abs(dist_52h):.1f}% of 52-week high (₹{h52:.2f}) — strong price leadership.")
    if rvol >= 1.5:
        strengths.append(f"Elevated volume participation today (RVOL {rvol:.1f}x).")
    if p3m <= -15.0:
        risks.append(f"Down {abs(p3m):.1f}% over 3 months — watch for base formation before chasing.")

    if not strengths:
        strengths.append("Consolidating within multi-week range with balanced participation.")
    if not risks:
        risks.append("Monitor sector rotation and broader Nifty breadth for follow-through.")

    summary = (
        f"{sym} operates in the {sector} space and trades at ₹{ltp:.2f} ({chg_1d:+.2f}% today). "
        f"Over 1W / 1M / 3M it has delivered {p1w:+.1f}% / {p1m:+.1f}% / {p3m:+.1f}%, "
        f"sitting {abs(dist_52h):.1f}% {'below' if dist_52h < 0 else 'above'} its 52W high (₹{h52:.2f}) "
        f"and {dist_52l:+.1f}% from its 52W low (₹{l52:.2f})."
    )

    news_items = []
    catalyst_badge = None
    try:
        from backend_py.engine.news_catalyst_service import news_catalyst_service
        cat_info = news_catalyst_service.get_stock_catalyst_info(sym)
        news_items = cat_info.get("live_headlines") or []
        catalyst_badge = cat_info.get("catalyst_badge")
    except Exception:
        pass

    return {
        "success": True,
        "symbol": sym,
        "sector": sector,
        "ltp": round(ltp, 2),
        "summary": summary,
        "catalyst_badge": catalyst_badge,
        "news": news_items,
        "metrics": {
            "perf1D": round(chg_1d, 2),
            "perf1W": round(p1w, 2),
            "perf1M": round(p1m, 2),
            "perf3M": round(p3m, 2),
            "sectorAvg1M": round(sec_avg_1m, 2),
            "relStrength1M": round(rel_1m, 2),
            "rvol": round(rvol, 2),
            "high52W": round(h52, 2),
            "low52W": round(l52, 2),
            "above50Dma": abv50,
            "above200Dma": abv200,
        },
        "peers": [
            {
                "symbol": p["symbol"],
                "ltp": round(float(p.get("price") or p.get("ltp") or 0), 2),
                "day": round(float(p.get("perf1D") or p.get("todayChangePercent") or 0), 2),
                "perf1M": round(float(p.get("perf1M") or 0), 2),
            }
            for p in peers_sorted[:5]
        ],
        "strengths": strengths,
        "risks": risks,
    }
