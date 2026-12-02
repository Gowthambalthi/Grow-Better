with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8', errors='ignore') as f:
    text = f.read()

import re
pos = 0
while True:
    idx = text.find('"select",', pos)
    if idx == -1:
        break
    print("Match at", idx)
    print(text[max(0, idx-50):min(len(text), idx+300)])
    print("="*50)
    pos = idx + 9
