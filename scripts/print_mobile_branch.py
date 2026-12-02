with open('data/volumelens_dump/assets/MoneyFlow-DXKiMZjc.js', 'r', encoding='utf-8') as f:
    js = f.read()

idx = js.find('14px 16px 32px')
print("=== MOBILE BRANCH ===")
print(js[idx: idx + 3000])
