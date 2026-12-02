with open('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'r', encoding='utf-8') as f:
    js = f.read()

import re
matches = [m.start() for m in re.finditer(r'jsx\(\s*Pe\s*,', js)]
print("Pe calls:", len(matches))
for idx in matches:
    print(js[max(0, idx - 200): min(len(js), idx + 300)])
