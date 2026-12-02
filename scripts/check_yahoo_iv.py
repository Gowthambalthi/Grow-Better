with open('backend_py/engine/orderflow_engine.py', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('def _fetch_yahoo_candles')
print(text[idx:idx+700])
