with open('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'r', encoding='utf-8') as f:
    js = f.read()

import re
matches = [m.start() for m in re.finditer(r'getContext\([\'\"]2d[\'\"]\)', js)]
print("getContext('2d') matches:", len(matches))
for idx in matches:
    print("--- CANVAS CONTEXT FOUND AT", idx, "---")
    print(js[max(0, idx - 500): min(len(js), idx + 1500)])
