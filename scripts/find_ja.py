txt = open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8').read()
idx = 107796
def_idx = txt.rfind('ja=', 0, idx)
if def_idx == -1:
    def_idx = txt.rfind('function ja', 0, idx)
print('ja at', def_idx)
print(txt[def_idx:def_idx+800])
