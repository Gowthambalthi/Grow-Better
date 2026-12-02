with open("data/volumelens_dump/assets/MoneyFlow-DXKiMZjc.js", "r", encoding="utf-8") as f:
    code = f.read()

import re
matches = [m.start() for m in re.finditer(r'locked|hasAccess|coins|pass|cost', code, re.IGNORECASE)]
print(f"Matches for lock/pass/coins in MoneyFlow: {len(matches)}")
for idx in matches:
    print(code[max(0, idx - 40):min(len(code), idx + 60)])
    print("-" * 30)
