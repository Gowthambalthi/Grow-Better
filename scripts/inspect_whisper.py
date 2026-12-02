with open('backend_py/engine/market_eye_engine.py', 'r', encoding='utf-8') as f:
    c = f.read()

idx = c.find('f"KEY LEVELS:')
print(c[idx-100:idx+600])
