with open('data/volumelens_dump/assets/MoneyFlow-DXKiMZjc.js', 'r', encoding='utf-8') as f:
    js = f.read()

import re
m = re.search(r'class\s+ws\b|function\s+ws\b', js)
if m:
    idx = m.start()
    print("Found ws at:", idx)
    print(js[idx: idx + 2000])
