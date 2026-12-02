with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re

# find definition of at
# const at = ...
matches = [m.start() for m in re.finditer(r'\bat\s*=\s*\[', text)]
for m in matches:
    print("at array:", text[m:m+1500])
