with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re

# Search for where 'at' is defined
matches = [m.start() for m in re.finditer(r'\bat\s*=', text)]
for m in matches:
    print("Match at:", text[m:m+200])

# Search for where U( or L is defined
pos = text.find('"Top Movers universe"')
print("\nBefore 'Top Movers universe' (1000 to 2000 chars back):")
print(text[pos - 2000 : pos - 1000])
