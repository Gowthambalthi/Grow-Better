with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    code = f.read()

import re
matches = [m.start() for m in re.finditer(r'export\{[^}]*\bsa\b', code)]
for p in matches:
    print(code[p:p+300])

# Also find sa as an export
matches2 = [m.start() for m in re.finditer(r'\bas\s+sa\b', code)]
for p in matches2:
    print(code[max(0, p-50):p+50])
