with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'nxt-toolbar', text)]
print('Matches for nxt-toolbar:', len(matches))
for idx in matches[:5]:
    print('--- MATCH AT', idx)
    print(text[max(0, idx-60):min(len(text), idx+200)])
