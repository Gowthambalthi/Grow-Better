txt = open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8').read()
import re
for m in re.finditer(r'\b(?:const|let|var|function)\s+w\b', txt):
    print("w declared at", m.start(), ":", txt[m.start():m.start()+200])
