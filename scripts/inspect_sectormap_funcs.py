with open('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'r', encoding='utf-8') as f:
    js = f.read()

import re

for fn in ['Bs', 'Pn', 'Yn', 'Ln', 'Rn', 'Le']:
    pattern = rf'(?:function {fn}\b|const {fn}\s*=)'
    m = re.search(pattern, js)
    if m:
        idx = m.start()
        print(f"=== {fn} Definition ===")
        print(js[idx: idx + 600])
        print("="*40)
