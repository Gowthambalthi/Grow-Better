with open('data/volumelens_dump/assets/CustomScanner-ReHwZ8FH.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'(function Et|const Et\s*=)', text)]
for idx in matches:
    print(text[idx-50:idx+450])
