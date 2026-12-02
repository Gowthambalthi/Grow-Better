with open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'\bNe\s*=', text)]
for m in matches:
    print("Ne definition:", text[m:m+250])
