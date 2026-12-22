with open('data/volumelens_dump/assets/CustomScanner-ReHwZ8FH.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'Add Filter', text, re.IGNORECASE)]
print("Matches:", len(matches))
for idx in matches:
    print(text[max(0, idx-200):min(len(text), idx+300)])
