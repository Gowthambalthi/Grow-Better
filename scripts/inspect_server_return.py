with open('backend_py/server.py', 'r', encoding='utf-8') as f:
    c = f.read()

idx = c.find('orderflow_engine._enrich_candles_with_orderflow')
print(c[idx-300:idx+600])
