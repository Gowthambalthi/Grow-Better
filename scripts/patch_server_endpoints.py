with open('backend_py/server.py', 'r', encoding='utf-8') as f:
    text = f.read()

# 1. Update api_fno_option_chain
old_chain = '''def api_fno_option_chain(underlying: Optional[str] = None, symbol: Optional[str] = None, expiry: Optional[str] = None):
    u = (underlying or symbol or "NIFTY").strip().upper()
    return FnoEngine.generate_option_chain(u, expiry=expiry)'''

new_chain = '''def api_fno_option_chain(underlying: Optional[str] = None, symbol: Optional[str] = None, expiry: Optional[str] = None):
    u = (underlying or symbol or "NIFTY").strip().upper()
    q = market_engine.get_quote(u)
    spot = float(q.get("ltp") or 0.0)
    return FnoEngine.generate_option_chain(u, live_spot=spot if spot > 0 else None, expiry=expiry)'''

text = text.replace(old_chain, new_chain)

# 2. Update api_fno_cc_dashboard
old_dash = '''def api_fno_cc_dashboard(underlying: Optional[str] = None, symbol: Optional[str] = None):
    u = (underlying or symbol or "NIFTY").upper()
    key = {"BANKNIFTY": "NIFTY BANK", "NIFTY": "NIFTY 50", "SENSEX": "BSE:SENSEX"}.get(u, "NIFTY 50")
    q = _live_index_quote(key)
    return FnoEngine.generate_dashboard_snapshot(u, live_spot=q.get("lastPrice"), live_change_pct=q.get("pChange"))'''

new_dash = '''def api_fno_cc_dashboard(underlying: Optional[str] = None, symbol: Optional[str] = None):
    u = (underlying or symbol or "NIFTY").upper()
    q = market_engine.get_quote(u)
    spot = float(q.get("ltp") or 0.0)
    p_chg = float(q.get("pChange") or 0.0)
    return FnoEngine.generate_dashboard_snapshot(u, live_spot=spot if spot > 0 else None, live_change_pct=p_chg if spot > 0 else None)'''

text = text.replace(old_dash, new_dash)

# 3. Update api_mentor_narration
old_narration_part = '''    try:
        quote = market_engine.get_quote(symbol) or {}
    except Exception:
        quote = {}
    ltp = float(quote.get("ltp") or 25800.60)
    change_pct = float(quote.get("pChange") or 1.12)
    bias = "Bullish" if change_pct > 0.3 else "Neutral"'''

new_narration_part = '''    quote = market_engine.get_quote(symbol) or {}
    ltp = float(quote.get("ltp") or (25014.0 if "NIFTY" in symbol.upper() else 1000.0))
    change_pct = float(quote.get("pChange") or 0.0)
    bias = "Bullish" if change_pct > 0.3 else ("Bearish" if change_pct < -0.3 else "Neutral")'''

text = text.replace(old_narration_part, new_narration_part)

# 4. Update api_orderflow_analyze_price_action
old_pa_part = '''    try:
        quote = market_engine.get_quote(symbol) or {}
    except Exception:
        quote = {}
        
    ltp = float(quote.get("ltp") or 25800.60)
    change_pct = float(quote.get("pChange") or 1.12)
    bias = "bullish" if change_pct > 0.3 else ("bearish" if change_pct < -0.3 else "neutral")'''

new_pa_part = '''    quote = market_engine.get_quote(symbol) or {}
    ltp = float(quote.get("ltp") or (25014.0 if "NIFTY" in symbol.upper() else 1000.0))
    change_pct = float(quote.get("pChange") or 0.0)
    bias = "bullish" if change_pct > 0.3 else ("bearish" if change_pct < -0.3 else "neutral")'''

text = text.replace(old_pa_part, new_pa_part)

# 5. Update api_pattern_overlay
old_po_part = '''    try:
        quote = market_engine.get_quote(sym) or {}
    except Exception:
        quote = {}
    ltp = float(quote.get("ltp") or (25800.60 if "NIFTY" in sym else 1500.0))
    p_chg = float(quote.get("pChange") or 1.12)'''

new_po_part = '''    quote = market_engine.get_quote(sym) or {}
    ltp = float(quote.get("ltp") or (25014.0 if "NIFTY" in sym else 1000.0))
    p_chg = float(quote.get("pChange") or 0.0)'''

text = text.replace(old_po_part, new_po_part)

with open('backend_py/server.py', 'w', encoding='utf-8') as f:
    f.write(text)

print("Updated server.py endpoints successfully")
