with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'\bjl\b', text)]
print('Matches for jl:', len(matches))
for idx in matches:
    print('--- MATCH AT', idx)
    print(text[max(0, idx-50):min(len(text), idx+150)])
