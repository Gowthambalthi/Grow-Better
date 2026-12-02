with open('backend_py/engine/orderflow_engine.py', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('def _enrich_candles_with_orderflow')
print(text[idx:idx+1500])
