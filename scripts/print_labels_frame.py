with open('data/volumelens_dump/assets/MoneyFlow-DXKiMZjc.js', 'r', encoding='utf-8') as f:
    js = f.read()

idx = js.find('this.flash')
print("=== text labels in frame ===")
print(js[idx: idx + 3500])
