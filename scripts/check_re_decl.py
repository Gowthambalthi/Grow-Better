with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'\bre\s*=', text)]
print('Matches for re =:', len(matches))
for idx in matches[:5]:
    print('--- MATCH AT', idx)
    print(text[max(0, idx-50):min(len(text), idx+100)])
