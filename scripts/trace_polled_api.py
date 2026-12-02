with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re

for m in re.finditer(r'usePolledApi\s*\(', text):
    start = m.start()
    print("usePolledApi call:")
    print(text[start:start+300])
