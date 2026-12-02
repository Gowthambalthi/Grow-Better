with open('data/volumelens_dump/assets/DeskNexusChart-TbtVwsx2.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'topbar|ohlc|overlay', text, re.IGNORECASE)]
print('Matches in DeskNexusChart:', len(matches))
for idx in matches[:10]:
    print('--- MATCH AT', idx)
    print(text[max(0, idx-50):min(len(text), idx+150)])
