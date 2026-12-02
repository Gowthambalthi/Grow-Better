with open('data/volumelens_dump/assets/MoneyFlow-DXKiMZjc.js', 'r', encoding='utf-8') as f:
    js = f.read()

import re
m = re.search(r'function\s+qe\b', js)
if m:
    idx = m.start()
    print("=== function qe ===")
    print(js[idx: idx + 1200])
