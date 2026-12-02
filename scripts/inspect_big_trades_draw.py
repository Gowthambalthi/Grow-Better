with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    c = f.read()

import re
for m in re.finditer(r'bigTrades', c):
    idx = m.start()
    print('Match at', idx, repr(c[max(0, idx-40):min(len(c), idx+140)]))
