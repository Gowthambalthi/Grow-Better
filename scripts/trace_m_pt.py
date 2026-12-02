with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re

# find definition of M
matches = [m.start() for m in re.finditer(r'\bM\s*=', text)]
for m in matches:
    print("M definition:", text[m:m+200])

# Also let's inspect the entire `pt` component function
pos_pt = text.find('pt=({stock:t,type:n')
print("\nEntire pt component:")
print(text[pos_pt:pos_pt+2000])
