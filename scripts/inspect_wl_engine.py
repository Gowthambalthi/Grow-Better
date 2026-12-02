with open('backend_py/engine/my_trades_engine.py', 'r', encoding='utf-8') as f:
    c = f.read()

idx = c.find('"ohlc": {')
print(c[idx-500:idx])
