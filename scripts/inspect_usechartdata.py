import re

with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8', errors='ignore') as f:
    code = f.read()

# Find any API URLs
urls = re.findall(r'["\'](/[a-zA-Z0-9_\-\/\:]+)["\']', code)
print("=== URLs in useChartData ===")
for u in set(urls):
    if any(k in u.lower() for k in ['chart', 'candle', 'orderflow', 'delta', 'footprint', 'quote', 'market', 'trade']):
        print(u)

# Find how candles are fetched
matches = [m.start() for m in re.finditer(r'candles', code, re.IGNORECASE)]
print(f"\nFound {len(matches)} matches for candles")
for idx in matches[:5]:
    print(code[max(0, idx-80):min(len(code), idx+120)])
    print("-" * 50)
