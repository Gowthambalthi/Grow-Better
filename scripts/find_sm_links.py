with open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8') as f:
    code = f.read()

import re
matches = [m.start() for m in re.finditer(r'Smart Money', code)]
for p in matches:
    print("---")
    print(code[max(0, p-60):min(len(code), p+150)])
