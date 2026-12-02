txt = open('data/volumelens_dump/assets/Layout-Dg9fB4Sy.js', 'r', encoding='utf-8').read()
idx = 128657
start = txt.rfind('const i=', 0, idx)
if start == -1:
    start = txt.rfind('let i=', 0, idx)
print('i at', start)
print(txt[start:start+300])
