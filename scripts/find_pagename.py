txt = open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8').read()
import re
for m in re.finditer(r'pageName', txt):
    idx = m.start()
    print("pageName at", idx, ":", txt[max(0, idx-100):idx+100])
    break
