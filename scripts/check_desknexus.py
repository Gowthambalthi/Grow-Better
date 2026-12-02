with open('data/volumelens_dump/assets/DeskNexusChart-TbtVwsx2.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'nxt-toolbar|nexus-top-bar|nexus-ohlc-overlay', text)]
print('Matches in DeskNexusChart:', len(matches))
for m in matches[:10]:
    print('--- MATCH AT', m)
    print(text[max(0, m-50):min(len(text), m+200)])
