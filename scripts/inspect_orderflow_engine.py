with open('backend_py/engine/orderflow_engine.py', 'r', encoding='utf-8') as f:
    c = f.read()

idx = c.find('def get_session_candles')
print(c[idx:idx+1200])
