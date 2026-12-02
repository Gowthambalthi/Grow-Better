txt = open('data/volumelens_dump/assets/Layout-Dg9fB4Sy.js', 'r', encoding='utf-8').read()
import re
print("Layout length:", len(txt))
for m in re.finditer(r'max-w-|w-|px-|mx-|flex-1', txt):
    idx = m.start()
    span = txt[max(0, idx-20):idx+80]
    if 'max-w' in span or 'container' in span:
        print(span)
