with open('data/volumelens_dump/assets/SmartMoney-v3.js', 'r', encoding='utf-8') as f:
    code = f.read()

import re
matches = re.findall(r'["\']([^"\']*(?:get|post|api|smart|order|fno|track)[^"\']*)["\']', code, re.IGNORECASE)
for m in sorted(set(matches))[:30]:
    print(" ", m)

print("\nFirst 1000 chars:")
print(code[:1000])
