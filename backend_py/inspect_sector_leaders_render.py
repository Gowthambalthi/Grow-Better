with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    content = f.read()

idx = content.find('_[T]')
if idx == -1: idx = content.find('_[a]')
print(content[idx:idx + 1500])
