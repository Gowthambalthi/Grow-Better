with open('data/volumelens_dump/assets/MoneyFlow-DXKiMZjc.js', 'r', encoding='utf-8') as f:
    js = f.read()

idx = js.find('whale(n){') or js.find('whale(')
print(js[idx: idx + 800])
