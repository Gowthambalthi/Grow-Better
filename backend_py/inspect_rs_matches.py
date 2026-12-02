with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    content = f.read()

import re
matches = [m.start() for m in re.finditer(r'\bRs\b', content)]
print('Matches for Rs:', matches)
for m in matches[:5]:
    print('---')
    print(content[max(0, m - 50):m + 200])
