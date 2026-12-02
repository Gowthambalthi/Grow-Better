with open('data/volumelens_dump/assets/SmartMoney-v3.js', 'r', encoding='utf-8') as f:
    code = f.read()

import re
matches = re.findall(r'o\.get\([`"\']([^`"\']+)[`"\']\)', code)
print("Endpoints called by o.get:")
for m in sorted(set(matches)):
    print(" ", m)
