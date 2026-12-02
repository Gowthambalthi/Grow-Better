with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    content = f.read()

import re
matches = [m.start() for m in re.finditer(r'_\[[a-zA-Z0-9_$]+\]', content)]
print('Matches for _[...]:', matches)
for m in matches:
    print('---')
    print(content[max(0, m - 50):m + 300])
