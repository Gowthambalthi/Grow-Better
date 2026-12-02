with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    code = f.read()

import re
for m in re.finditer(r'0\.05', code):
    idx = m.start()
    print(code[max(0, idx - 150):min(len(code), idx + 150)])
    print("=" * 40)
