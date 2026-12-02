with open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'\bHt\s*=', text)]
print('Matches for Ht =:', len(matches))
for m in matches:
    print(repr(text[m:m+200]))
