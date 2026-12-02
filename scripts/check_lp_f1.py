with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    c = f.read()

import re
for name in ['lp', 'F1', 'E1', 'D1', 'B1']:
    m = re.search(rf'(function\s+{name}\b|const\s+{name}\s*=)', c)
    if m:
        p = m.start()
        print(f"=== {name} ===")
        print(c[p:p+350])
