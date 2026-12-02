import glob, re

for f in glob.glob('data/volumelens_dump/assets/*.js'):
    txt = open(f, 'r', encoding='utf-8').read()
    if 'order-flow' in txt:
        for m in re.finditer(r'path:"/order-flow"', txt):
            print("Found in", f, "at", m.start())
            print(txt[max(0, m.start()-200):m.end()+300])
