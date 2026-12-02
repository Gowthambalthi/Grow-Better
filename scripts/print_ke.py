with open('data/volumelens_dump/assets/MoneyFlow-DXKiMZjc.js', 'r', encoding='utf-8') as f:
    js = f.read()

idx = js.find('function Ke(')
print("=== function Ke ===")
print(js[idx: idx + 3500])
