with open('data/volumelens_dump/assets/MoneyFlow-DXKiMZjc.js', 'r', encoding='utf-8') as f:
    js = f.read()

idx = 1439
start_fn = js.rfind('function', 0, idx)
print(js[start_fn: idx + 1000])
