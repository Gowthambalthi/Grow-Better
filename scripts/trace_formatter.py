with open('data/volumelens_dump/assets/formatters-Bai_Z5sq.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re

for m in re.finditer(r'function\s+([a-zA-Z0-9_]+)\b', text):
    fname = m.group(1)
    print("Function:", fname, text[m.start():m.start()+150])

print("Exports of formatters:")
print(text[text.rfind('export{'):])
