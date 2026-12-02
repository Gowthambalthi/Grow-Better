with open('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'r', encoding='utf-8') as f:
    js = f.read()

import re
m = re.search(r'function Cn\(', js)
if m:
    idx = m.start()
    print("=== function Cn ===")
    print(js[idx: idx + 1200])
