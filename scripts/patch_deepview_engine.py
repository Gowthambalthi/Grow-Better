with open('backend_py/engine/deepview_engine.py', 'r', encoding='utf-8') as f:
    text = f.read()

# Replace â‚¹ with ₹
text = text.replace('â‚¹', '₹')

# Update RELIANCE 52-week high in profiles
old_rel = '''            "fiftyTwoWeekLow": 1115.0,
            "fiftyTwoWeekHigh": 1320.0,'''

new_rel = '''            "fiftyTwoWeekLow": 1115.0,
            "fiftyTwoWeekHigh": 1420.0,'''

text = text.replace(old_rel, new_rel)

# Update ltp resolution
old_ltp_block = '''        ltp = float(quote.get("ltp") or (25800.60 if "NIFTY" in sym else 1187.0)) if quote else (25800.60 if "NIFTY" in sym else 1187.0)
        pchange = float(quote.get("pChange") or 1.12) if quote else 1.12'''

new_ltp_block = '''        if not quote or not quote.get("ltp"):
            try:
                from backend_py.engine.market_engine import MarketEngine
                me = MarketEngine.get_instance()
                q = me.get_quote(sym)
                if q and q.get("ltp"):
                    quote = q
            except Exception:
                pass

        ltp = float(quote.get("ltp") or (25014.0 if "NIFTY" in sym else prof.get("currentPrice", 1000.0))) if quote else (25014.0 if "NIFTY" in sym else prof.get("currentPrice", 1000.0))
        pchange = float(quote.get("pChange") or 0.0) if quote else 0.0'''

text = text.replace(old_ltp_block, new_ltp_block)

with open('backend_py/engine/deepview_engine.py', 'w', encoding='utf-8') as f:
    f.write(text)

print("Patched deepview_engine.py successfully")
