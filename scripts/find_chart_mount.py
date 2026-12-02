with open('data/volumelens_dump/assets/DeskNexusChart-TbtVwsx2.js', 'r', encoding='utf-8') as f:
    code = f.read()

import re
matches = [m.start() for m in re.finditer(r'viewport|setCandles|autoScroll|scrollTo', code)]
print("Matches in DeskNexusChart:", len(matches))
for p in matches[:10]:
    print("---")
    print(code[max(0, p-60):min(len(code), p+120)])
