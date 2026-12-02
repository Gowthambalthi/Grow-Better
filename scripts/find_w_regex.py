txt = open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8').read()
idx = 107796
import re
for m in re.finditer(r'\bw\s*=', txt[:idx]):
    print("w= at", m.start(), ":", txt[m.start():m.start()+200])
