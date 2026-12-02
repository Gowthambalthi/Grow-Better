with open("data/volumelens_dump/assets/VirtualPositions-DBEcDEAS.js", "r", encoding="utf-8") as f:
    text = f.read()

import re
matches = re.findall(r'["\'](/[^"\']+)["\']', text)
for m in sorted(set(matches)):
    if any(k in m for k in ['fno', 'api', 'position', 'virtual', 'strategy', 'builder']):
        print(m)
