with open('data/volumelens_dump/assets/MoneyFlow-DXKiMZjc.js', 'r', encoding='utf-8') as f:
    js = f.read()

idx = js.find('frame(')
print("=== frame method ===")
print(js[idx: idx + 3500])
