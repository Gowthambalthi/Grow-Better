txt = open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8').read()
import re
for m in re.finditer(r'import\s*\{[^}]*\}\s*from', txt[:5000]):
    print(m.group(0))
