with open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re

for m in re.finditer(r'\bco\s*=', text):
    start = m.start()
    print("co definition:", text[start:start+250])
