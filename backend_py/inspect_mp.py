import re

with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    content = f.read()

paths = set(re.findall(r'["\'](/[a-zA-Z0-9_\-\/\?=&]+)["\']', content))
api_paths = [p for p in paths if p.startswith('/market') or p.startswith('/api')]
print('Endpoints in MarketPulse:')
for p in sorted(api_paths):
    print(' ', p)
