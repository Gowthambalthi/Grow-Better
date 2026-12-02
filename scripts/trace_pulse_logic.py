with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re

# find where "Top Movers universe" is used and trace backwards
pos = text.find('"Top Movers universe"')
print(text[max(0, pos - 2500):pos])
