with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'nexus-ohlc-overlay', text)]
print('Matches for nexus-ohlc-overlay:', len(matches))
for idx in matches:
    print('--- MATCH AT', idx)
    print(text[max(0, idx-100):min(len(text), idx+300)])
