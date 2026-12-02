with open('data/volumelens_dump/assets/MoneyFlow-DXKiMZjc.js', 'r', encoding='utf-8') as f:
    js = f.read()

idx = js.find('const V=j.useMemo(()=>')
print(js[idx: idx + 2500])
