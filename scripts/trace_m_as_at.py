with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'\bM\s+as\s+at\b', text)]
for m in matches:
    print(text[max(0, m - 100):m + 100])
