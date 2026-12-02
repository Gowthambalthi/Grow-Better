with open('backend_py/server.py', 'r', encoding='utf-8') as f:
    text = f.read()

target = '''    return {
        "success": True,
        "symbol": clean_sym,
        "timeframe": tf,
        "quote": {
            "ltp": ltp,
            "change": chg,
            "changePct": chg_pct,
            "open": open_p,
            "high": high_p,
            "low": low_p,
            "close": prev_close,
            "volume": vol
        },'''

repl = '''    last_candle = formatted_candles[-1] if formatted_candles else {}
    session_cvd = int(last_candle.get("cvd") or cum_cvd)
    last_bar_delta = int(last_candle.get("delta") or 0)
    session_vol = sum(int(c.get("volume") or 0) for c in formatted_candles)
    buyer_pct = round(((session_vol + session_cvd) / (2 * max(1, session_vol))) * 100, 1)

    return {
        "success": True,
        "symbol": clean_sym,
        "timeframe": tf,
        "delta": last_bar_delta,
        "cvd": session_cvd,
        "sessionDelta": session_cvd,
        "buyerPct": buyer_pct,
        "quote": {
            "ltp": ltp,
            "change": chg,
            "changePct": chg_pct,
            "open": open_p,
            "high": high_p,
            "low": low_p,
            "close": prev_close,
            "prevClose": prev_close,
            "volume": vol,
            "delta": last_bar_delta,
            "cvd": session_cvd,
            "sessionDelta": session_cvd,
            "buyerPct": buyer_pct
        },'''

assert target in text, "target not found in server.py"
text = text.replace(target, repl)

with open('backend_py/server.py', 'w', encoding='utf-8') as f:
    f.write(text)
print('Successfully updated server.py!')
