with open('backend_py/server.py', 'r', encoding='utf-8') as f:
    c = f.read()

idx = c.find('syntheticBigTrades')
print(c[idx-500:idx+200])
