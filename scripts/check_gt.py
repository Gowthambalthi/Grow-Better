with open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'\bGt\b', text)]
print('Matches for Gt:', len(matches))
for m in matches:
    print(repr(text[max(0, m-50):min(len(text), m+100)]))
