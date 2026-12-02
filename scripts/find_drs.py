with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    code = f.read()

import re
matches = [m.start() for m in re.finditer(r'DEFAULT_RIGHT_SPACE', code)]
for p in matches:
    print(code[max(0, p-60):min(len(code), p+100)])
