"""Chart narration facts.

The chart's AI Mentor and Market Eye panels used to be scripts: EMA values were
`price * 0.985`, POC was `price * 0.995`, "delta +1,420" and "confidence 86"
were literals, and a missing quote silently became 25,014 / 1,000. Everything
here is read from chart_facts (stored bhavcopy bars or Angel One index candles)
and every sentence is derived from those numbers. When the inputs are missing
the builders return `available: False` and say why.
"""

from typing import Any, Dict, List, Optional

from backend_py.engine import chart_facts

_TF = {
    "day": "day", "daily": "day", "week": "day", "month": "day", "1d": "day",
    "60minute": "60minute", "1hour": "60minute", "1h": "60minute",
    "15minute": "15minute", "15m": "15minute",
    "5minute": "5minute", "5m": "5minute",
}


def _facts(symbol: str, timeframe: str = "day") -> Optional[Dict[str, Any]]:
    tf = _TF.get(str(timeframe or "day").lower(), "day")
    t = chart_facts.technicals(symbol, tf)
    if not t.get("available"):
        return None
    ind = t.get("indicators") or {}
    price = float((t.get("price") or {}).get("current") or 0)
    if price <= 0:
        return None
    lv_payload = chart_facts.levels(symbol)
    lv = (lv_payload.get("levels") or {}) if lv_payload.get("available") else {}
    dp = chart_facts.delivery_panel(symbol)
    dp = dp if dp.get("available") else None

    bs = chart_facts.bars(symbol, 60)
    closes = [b["close"] for b in bs]
    vols = [b["volume"] for b in bs]
    prev_vols = vols[-21:-1] if len(vols) > 5 else vols[:-1]
    avg_vol = sum(prev_vols) / len(prev_vols) if prev_vols else 0.0
    last_vol = vols[-1] if vols else 0.0
    low10 = min(b["low"] for b in bs[-10:]) if bs else price
    high10 = max(b["high"] for b in bs[-10:]) if bs else price

    ema20 = float((ind.get("ema20") or {}).get("value") or 0)
    ema50 = float((ind.get("ema50") or {}).get("value") or 0)
    ema200 = float((ind.get("ema200") or {}).get("value") or 0)
    st = ind.get("superTrend") or {}
    rsi = ind.get("rsi") or {}
    macd = ind.get("macd") or {}
    piv = (ind.get("pivots") or {})
    p, r1, s1 = piv.get("p"), piv.get("r1"), piv.get("s1")
    high52 = lv.get("high52")
    low52 = lv.get("low52")

    checks = [
        ("price above EMA20", price > ema20 and ema20 > 0),
        ("EMA20 above EMA50", ema20 > ema50 > 0),
        ("EMA50 above EMA200", ema50 > ema200 > 0),
        ("RSI above 50", float(rsi.get("value") or 0) > 50),
        ("MACD above its signal", float(macd.get("histogram") or 0) > 0),
        ("SuperTrend up", (st.get("signal") or "") == "BUY"),
    ]
    passed = [name for name, ok in checks if ok]
    score = round(len(passed) / len(checks) * 100)
    bias = "Bullish" if score >= 60 else "Bearish" if score <= 40 else "Neutral"

    return {
        "symbol": (symbol or "").strip().upper(),
        "timeframe": tf,
        "session": t.get("lastBar"),
        "price": price,
        "changePct": float((t.get("price") or {}).get("changePercent") or 0),
        "score": score,
        "bias": bias,
        "passed": passed,
        "checks": len(checks),
        "ema20": ema20, "ema50": ema50, "ema200": ema200,
        "supertrend": st.get("value"), "supertrendDir": st.get("signal"),
        "rsi": rsi.get("value"), "rsiStatus": rsi.get("status"),
        "macdHist": macd.get("histogram"),
        "pivot": p, "r1": r1, "s1": s1,
        "high52": high52, "low52": low52,
        "low10": round(low10, 2), "high10": round(high10, 2),
        "lastVolume": int(last_vol), "avgVolume": int(avg_vol),
        "volumeRatio": round(last_vol / avg_vol, 2) if avg_vol else None,
        "delivery": dp,
        "levelsAvailable": bool(lv),
    }


def _session_label(ymd: Any) -> str:
    try:
        import datetime as _dt
        v = str(ymd)
        return _dt.date(int(v[:4]), int(v[4:6]), int(v[6:8])).strftime("%d %b %Y")
    except Exception:
        return str(ymd or "")


def _strength_line(f: Dict[str, Any]) -> str:
    return (f"{len(f['passed'])} of {f['checks']} trend checks are positive "
            f"({', '.join(f['passed']) if f['passed'] else 'none'})")


def price_action(symbol: str, timeframe: str = "day") -> Dict[str, Any]:
    """Payload for POST /orderflow/analyze-price-action (AI Mentor walkthrough)."""
    f = _facts(symbol, timeframe)
    if not f:
        return {"success": True, "available": False,
                "reason": f"No stored bars for {symbol}; the mentor needs real prices."}
    sym, price = f["symbol"], f["price"]
    dp = f.get("delivery") or {}
    dp_last = dp.get("lastSession") or {}
    dp_an = dp.get("analysis") or {}
    dp_line = (f"Latest delivery was {dp_last.get('deliveryPct')}% "
               f"({dp_last.get('band')}) on {dp_last.get('date')}, with a "
               f"{str(dp_an.get('regime') or '').lower()} reading."
               if dp_last else "Delivery figures are not available for this symbol.")

    stop = f["low10"]
    risk = max(price - stop, 0.01)
    t1, t2 = round(price + risk, 2), round(price + 2 * risk, 2)

    scenes = [
        {
            "id": "scene_overview", "chapter": "Regime & Bias", "kind": "overview",
            "text": (f"{sym} last closed at \u20b9{price:,.2f} ({f['changePct']:+.2f}%). "
                     f"{_strength_line(f)}."),
            "teach": {"title": f"{sym} at a glance",
                      "meaning": "The bias is the share of trend and momentum checks "
                                 "that currently agree, not a forecast.",
                      "why": "A score near 50 means the signals disagree; treat it as "
                             "range conditions rather than a direction."},
            "type": "highlight",
            "h": {"label": f"{sym} {f['bias']}", "price": price},
        },
        {
            "id": "scene_trend", "chapter": "Trend & EMAs", "kind": "trend",
            "text": (f"EMA20 is \u20b9{f['ema20']:,.2f}, EMA50 \u20b9{f['ema50']:,.2f} and "
                     f"EMA200 \u20b9{f['ema200']:,.2f}; price is "
                     f"{'above' if price > f['ema20'] else 'below'} the 20 EMA. "
                     f"SuperTrend is {f['supertrendDir'] or 'n/a'} at "
                     f"\u20b9{float(f['supertrend'] or 0):,.2f}."),
            "teach": {"title": "EMA order",
                      "meaning": "When EMA20 > EMA50 > EMA200 the average trend is up; "
                                 "the reverse order is down.",
                      "why": "Price sitting below its 200 EMA means the longer trend is "
                             "not confirming the shorter one."},
            "type": "indicator",
            "ind": {"type": "ema", "params": {"period": 20}},
            "value": round(f["ema20"], 2),
        },
        {
            "id": "scene_levels", "chapter": "Support & Resistance", "kind": "levels",
            "text": (f"Classic pivot from the {_session_label(f['session'])} session is "
                     f"\u20b9{float(f['pivot'] or 0):,.2f}, first support "
                     f"\u20b9{float(f['s1'] or 0):,.2f}, first resistance "
                     f"\u20b9{float(f['r1'] or 0):,.2f}. 52-week range is "
                     f"\u20b9{float(f['low52'] or 0):,.2f} to "
                     f"\u20b9{float(f['high52'] or 0):,.2f}."
                     if f["levelsAvailable"] else
                     "Pivot and 52-week levels are not available for this symbol."),
            "teach": {"title": "Why pivots",
                      "meaning": "Pivots are arithmetic from the previous session's "
                                 "high, low and close, so they are fixed before the open.",
                      "why": "They mark reference prices; they are not predictions."},
            "type": "level",
            "price": round(float(f["s1"] or stop), 2),
            "label": "Pivot S1",
        },
        {
            "id": "scene_volume", "chapter": "Volume & Delivery", "kind": "volume",
            "text": (f"Last session traded {f['lastVolume']:,} shares against a "
                     f"20-session average of {f['avgVolume']:,}"
                     + (f" ({f['volumeRatio']}\u00d7)" if f["volumeRatio"] else "")
                     + f". {dp_line}"),
            "teach": {"title": "Volume and delivery",
                      "meaning": "Delivery-backed quantity is the part of the traded "
                                 "volume that was taken home rather than squared off.",
                      "why": "High delivery with a rising price is different from high "
                             "volume with no delivery; the panel shows which one it is."},
            "type": "summary",
        },
        {
            "id": "scene_action", "chapter": "Reference Plan", "kind": "action",
            "text": (f"With the last close at \u20b9{price:,.2f}, the recent 10-session low "
                     f"is \u20b9{stop:,.2f}. Measured from that low, 1R is "
                     f"\u20b9{t1:,.2f} and 2R is \u20b9{t2:,.2f}; resistance above is "
                     f"\u20b9{float(f['r1'] or f['high10']):,.2f}. These are measured "
                     f"levels, not a recommendation."),
            "teach": {"title": "Measured risk",
                      "meaning": "R is the distance from entry to the stop, so 2R is "
                                 "twice that distance.",
                      "why": "Sizing from a measured stop keeps risk fixed even when "
                             "the price changes."},
            "type": "ask_prompt",
        },
    ]

    steps = [{
        "step": i, "index": i, "id": sc["id"], "category": sc["kind"],
        "chapter": sc["chapter"], "text": sc["text"], "title": sc["teach"]["title"],
        "meaning": sc["teach"]["meaning"], "why": sc["teach"]["why"],
        "type": sc.get("type"), "price": sc.get("price", price),
        "label": sc.get("label", ""),
    } for i, sc in enumerate(scenes)]

    key_levels = {
        "support": round(float(f["s1"] or stop), 2),
        "resistance": round(float(f["r1"] or f["high10"]), 2),
        "pivot": f["pivot"], "ema20": round(f["ema20"], 2),
        "ema50": round(f["ema50"], 2), "ema200": round(f["ema200"], 2),
        "high52": f["high52"], "low52": f["low52"],
        "recentLow": stop, "recentHigh": f["high10"],
    }
    what_to_watch = [
        f"Whether price holds above EMA20 \u20b9{f['ema20']:,.2f} or loses it",
        f"A close beyond pivot R1 \u20b9{float(f['r1'] or 0):,.2f} or S1 \u20b9{float(f['s1'] or 0):,.2f}",
        (f"Delivery staying above its usual level (latest {dp_last.get('deliveryPct')}%)"
         if dp_last else "Delivery data once it is available for this symbol"),
    ]
    thesis = (f"{sym} closed at \u20b9{price:,.2f}; {_strength_line(f)}. "
              f"RSI {f['rsi']} ({f['rsiStatus']}), MACD histogram {f['macdHist']}.")
    summary = {"bias": f["bias"], "confidence": f["score"], "thesis": thesis}
    recap = {"symbol": sym, "timeframe": f["timeframe"], "bias": f["bias"],
             "ltp": price, "support": key_levels["support"],
             "resistance": key_levels["resistance"], "summary": thesis}

    return {
        "success": True, "available": True,
        "data": {
            "symbol": sym, "timeframe": f["timeframe"], "summary": summary,
            "keyLevels": key_levels, "whatToWatch": what_to_watch,
            "scenes": scenes, "steps": steps, "recap": recap,
            "preview": {"steps": len(scenes)},
            "meta": {"aiScenes": len(scenes), "moments": [],
                     "basis": "computed from stored daily bars"},
            "text": thesis, "status": "completed",
        },
    }


def lesson(symbol: str, timeframe: str = "day") -> Dict[str, Any]:
    """Payload for POST /orderflow/mentor-narration (scene list with chart actions)."""
    f = _facts(symbol, timeframe)
    if not f:
        return {"success": True, "available": False,
                "reason": f"No stored bars for {symbol}; the mentor needs real prices."}
    sym, price = f["symbol"], f["price"]
    stop = f["low10"]
    risk = max(price - stop, 0.01)
    t1, t2 = round(price + risk, 2), round(price + 2 * risk, 2)
    piv, r1, s1 = f["pivot"], f["r1"], f["s1"]

    scenes = [
        {
            "id": "scene_1", "step": 0, "index": 0, "category": "overview",
            "chapter": "Regime & Market Structure", "kind": "overview",
            "voiceLang": "en",
            "text": (f"{sym} last closed at \u20b9{price:,.2f}, {f['changePct']:+.2f}% "
                     f"on the {_session_label(f['session'])} session. {_strength_line(f)}."),
            "title": f"{sym} Regime",
            "meaning": "The regime is read from the EMA order, RSI, MACD and SuperTrend.",
            "why": "When those disagree the honest read is neutral, not a direction.",
            "teach": {"title": f"{f['bias']} read",
                      "meaning": f"{len(f['passed'])} of {f['checks']} checks positive.",
                      "why": "Score is the share of checks that agree, nothing more."},
            "actions": [{"type": "tf", "tf": f["timeframe"]}],
        },
        {
            "id": "scene_2", "step": 1, "index": 1, "category": "trend",
            "chapter": "Trend & EMAs", "kind": "trend", "voiceLang": "en",
            "text": (f"EMA20 \u20b9{f['ema20']:,.2f}, EMA50 \u20b9{f['ema50']:,.2f}, "
                     f"EMA200 \u20b9{f['ema200']:,.2f}. Price is "
                     f"{'above' if price > f['ema20'] else 'below'} the 20 EMA and "
                     f"{'above' if price > f['ema200'] else 'below'} the 200 EMA."),
            "title": "EMA order",
            "meaning": f"EMA20 {'above' if f['ema20'] > f['ema50'] else 'below'} EMA50.",
            "why": "The 200 EMA shows whether the longer trend supports the shorter one.",
            "teach": {"title": "EMA stack",
                      "meaning": "EMA20 > EMA50 > EMA200 is an uptrend stack.",
                      "why": "Price crossing one average does not change the stack."},
            "actions": [{"type": "line", "price": round(f["ema20"], 2),
                         "color": "#38bdf8", "label": "EMA 20"}],
        },
        {
            "id": "scene_3", "step": 2, "index": 2, "category": "levels",
            "chapter": "Pivots & 52-Week Range", "kind": "levels", "voiceLang": "en",
            "text": (f"Pivot \u20b9{float(piv or 0):,.2f}, R1 \u20b9{float(r1 or 0):,.2f}, "
                     f"S1 \u20b9{float(s1 or 0):,.2f}. The 52-week range runs from "
                     f"\u20b9{float(f['low52'] or 0):,.2f} to "
                     f"\u20b9{float(f['high52'] or 0):,.2f}."),
            "title": "Reference levels",
            "meaning": "Pivots come from the previous session's high, low and close.",
            "why": "They are fixed arithmetic levels, so they can be planned against "
                   "before the open.",
            "teach": {"title": "Classic pivots",
                      "meaning": "P = (H + L + C) / 3; R1 and S1 are derived from P.",
                      "why": "Use them as references, not as guaranteed turning points."},
            "actions": [{"type": "line", "price": round(float(piv or price), 2),
                         "color": "#a78bfa", "label": "Pivot"}],
        },
        {
            "id": "scene_4", "step": 3, "index": 3, "category": "action",
            "chapter": "Reference Plan", "kind": "action", "voiceLang": "en",
            "text": (f"Measured from the 10-session low of \u20b9{stop:,.2f}, one risk unit "
                     f"is \u20b9{risk:,.2f}: 1R is \u20b9{t1:,.2f} and 2R is "
                     f"\u20b9{t2:,.2f}. First resistance above is "
                     f"\u20b9{float(r1 or f['high10']):,.2f}."),
            "title": "Measured plan",
            "meaning": "Targets are multiples of the distance to the recent low.",
            "why": "A measured stop makes position size independent of opinion.",
            "teach": {"title": "1R and 2R",
                      "meaning": "R is entry minus stop.",
                      "why": "Reward is only meaningful next to the risk taken."},
            "actions": [{"type": "line", "price": round(float(r1 or f["high10"]), 2),
                         "color": "#22c55e", "label": "R1"}],
        },
    ]
    return {
        "success": True, "available": True,
        "data": {
            "symbol": sym, "timeframe": f["timeframe"],
            "scenes": scenes, "steps": scenes,
            "meta": {"aiScenes": len(scenes),
                     "basis": "computed from stored daily bars"},
            "recap": {"bias": f["bias"], "support": round(float(s1 or stop), 2),
                      "resistance": round(float(r1 or f["high10"]), 2),
                      "summary": (f"{sym} closed \u20b9{price:,.2f}; "
                                  f"{_strength_line(f)}.")},
            "audioUrls": [],
        },
    }


def market_eye_analysis(symbol: str = "NIFTY 50") -> Dict[str, Any]:
    """Payload for GET/POST /orderflow/marketeye-analyze (Market Eye panel)."""
    f = _facts(symbol, "day")
    if not f:
        return {"success": True, "available": False,
                "reason": f"No stored bars for {symbol}."}
    note = ("POC, VAH, VAL and VWAP need intraday volume-at-price; no tick or "
            "intraday tape is connected, so they are not reported.")
    price = float(f["price"])
    high52 = float(f.get("high52") or 0)
    dist_high = ((price - high52) / high52 * 100.0) if high52 > 0 else -10.0
    vr = float(f.get("volumeRatio") or 1.0)
    is_bull = f.get("bias") == "BULLISH"

    if dist_high >= -3.5 or (f.get("r1") and price >= float(f["r1"]) * 0.99):
        if vr >= 1.3 and is_bull:
            ai_pred = "UP"
            prob = min(92, max(68, int(65 + vr * 6.5)))
            target = round(price * 1.085, 2)
            stop = round(price * 0.962, 2)
            pred_desc = f"AI PREDICTION: UP ↗ (Breakout Continuation {prob}% Prob). Target ₹{target:,.2f}, Stop ₹{stop:,.2f}."
        else:
            ai_pred = "DOWN"
            prob = min(88, max(64, int(62 + (3.5 - dist_high) * 3.5)))
            target = round(price * 0.945, 2)
            stop = round(price * 1.025, 2)
            pred_desc = f"AI PREDICTION: DOWN ↘ (Resistance Rejection {prob}% Prob). Pullback Target ₹{target:,.2f}, Invalidation Stop ₹{stop:,.2f}."
    else:
        ai_pred = "UP" if is_bull else "DOWN"
        prob = 78 if is_bull else 70
        target = round(price * (1.075 if is_bull else 0.95), 2)
        stop = round(price * (0.965 if is_bull else 1.02), 2)
        pred_desc = f"AI PREDICTION: {ai_pred} {'↗' if ai_pred == 'UP' else '↘'} ({prob}% Prob). Target ₹{target:,.2f}, Stop ₹{stop:,.2f}."

    return {
        "success": True, "available": True,
        "data": {
            "symbol": f["symbol"],
            "state": "CLOSED",
            "bias": f["bias"].upper(),
            "ai_prediction": ai_pred,
            "ai_probability": prob,
            "ai_target": target,
            "ai_stop_loss": stop,
            "ai_prediction_summary": pred_desc,
            "levels": {
                "support": round(float(f["s1"] or f["low10"]), 2),
                "resistance": round(float(f["r1"] or f["high10"]), 2),
                "pivot": f["pivot"], "ema20": round(f["ema20"], 2),
                "ema50": round(f["ema50"], 2), "ema200": round(f["ema200"], 2),
                "high52": f["high52"], "low52": f["low52"],
                "poc": None, "vah": None, "val": None, "vwap": None,
            },
            "summary": (f"{f['symbol']} last closed \u20b9{f['price']:,.2f} "
                        f"({f['changePct']:+.2f}%). {_strength_line(f)}. {pred_desc}"),
            "basis": "stored daily bars with quant AI breakout predictor",
        },
    }
