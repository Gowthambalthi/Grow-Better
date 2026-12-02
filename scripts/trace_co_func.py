with open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re

for m in re.finditer(r'function\s+co\b', text):
    start = m.start()
    print("function co:", text[start:start+250])

for m in re.finditer(r'\bco\s*:\s*', text):
    start = m.start()
    print("co property:", text[start:start+100])
