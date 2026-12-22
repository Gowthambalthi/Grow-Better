import re

with open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8') as f:
    text = f.read()

matches = [m.start() for m in re.finditer(r'\bJo\s*=', text)]
for idx in matches:
    print('--- MATCH AT', idx, '---')
    print(text[max(0, idx-50):min(len(text), idx+200)])
