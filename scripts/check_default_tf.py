import re

with open('data/volumelens_dump/assets/OrderFlow-79MJWPzI.js', 'r', encoding='utf-8', errors='ignore') as f:
    code = f.read()

# find default timeframe or interval
matches = re.findall(r'(\btimeframe\b[^,;]{1,40}|\binterval\b[^,;]{1,40})', code)
for m in matches[:15]:
    print(m)
