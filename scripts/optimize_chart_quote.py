with open('backend_py/server.py', 'r', encoding='utf-8') as f:
    text = f.read()

target = '''def api_chart_symbol_data(symbol: str, tf: str = "5m"):
    clean_sym = (symbol or "INFY").strip().upper()
    quotes = angel_engine.get_quotes([clean_sym]) if angel_engine and angel_engine.is_connected() else {}
    q = quotes.get(clean_sym, {})
    m = market_engine.stock_metrics.get(clean_sym, {})'''

repl = '''def api_chart_symbol_data(symbol: str, tf: str = "5m"):
    clean_sym = (symbol or "INFY").strip().upper()
    q = getattr(market_engine, "angel_quotes", {}).get(clean_sym) or {}
    m = market_engine.stock_metrics.get(clean_sym, {})
    if not q and angel_engine and angel_engine.is_connected():
        try:
            quotes = angel_engine.get_quotes([clean_sym], max_age_seconds=60.0)
            q = quotes.get(clean_sym, {})
        except Exception:
            q = {}'''

assert target in text, "target not found in server.py"
text = text.replace(target, repl)

with open('backend_py/server.py', 'w', encoding='utf-8') as f:
    f.write(text)
print('Optimized quote lookup in api_chart_symbol_data')
