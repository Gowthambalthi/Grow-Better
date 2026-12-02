with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    content = f.read()

idx = content.find('function Rs')
if idx == -1: idx = content.find('const Rs=')
print(content[idx:idx + 1500])
