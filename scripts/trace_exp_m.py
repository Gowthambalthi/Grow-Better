with open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re

# find export statement containing m as ...
exp = text[text.rfind('export{'):]
matches = [m.start() for m in re.finditer(r'\b[a-zA-Z0-9_]+\s+as\s+m\b', exp)]
for m in matches:
    print(exp[max(0, m - 20):m + 50])
