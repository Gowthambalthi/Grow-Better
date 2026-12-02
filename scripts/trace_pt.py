with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'\bpt\s*=', text)]
for m in matches:
    print("pt definition:", text[m:m+500])

pos_52 = text.find('52W High')
if pos_52 != -1:
    print("\n52W High in text:")
    print(text[max(0, pos_52 - 200):pos_52 + 300])
else:
    print("52W High literal not found")
