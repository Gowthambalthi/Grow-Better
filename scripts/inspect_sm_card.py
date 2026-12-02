with open('data/volumelens_dump/assets/SmartMoney-v3.js', 'r', encoding='utf-8') as f:
    c = f.read()

idx = c.find('Stocks Near 52-Week High')
print(c[idx+1000:idx+2200])
