with open('data/volumelens_dump/assets/MoneyFlow-DXKiMZjc.js', 'r', encoding='utf-8') as f:
    js = f.read()

import re

for comp in ['Qe', 'Ps', 'Is']:
    m = re.search(rf'function\s+{comp}\b', js)
    if m:
        idx = m.start()
        print(f"=== function {comp} ===")
        print(js[idx: idx + 800])
        print("="*40)
