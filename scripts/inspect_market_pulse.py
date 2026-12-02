import os
import re

path = 'data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js'
with open(path, 'r', encoding='utf-8') as f:
    code = f.read()

matches = [m.start() for m in re.finditer(r'te\(', code)]
for m in matches:
    print(code[max(0, m - 100):min(len(code), m + 200)])
    print("-" * 40)
