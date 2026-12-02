with open('data/volumelens_dump/assets/useChartData-CreKTRs0.css', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'nexus-top-bar|nexus-ohlc-overlay|nxt-toolbar', text)]
print('Matches in useChartData-CreKTRs0.css:', len(matches))
for idx in matches:
    print('--- MATCH AT', idx)
    print(text[max(0, idx-100):min(len(text), idx+300)])
