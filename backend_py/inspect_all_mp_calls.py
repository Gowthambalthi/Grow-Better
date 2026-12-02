with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    content = f.read()

import re
calls = re.findall(r'I\.get\([^\)]+\)', content)
for c in calls:
    print(c[:120])
