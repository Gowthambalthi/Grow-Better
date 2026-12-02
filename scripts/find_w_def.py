txt = open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8').read()
idx = 107796
# find where w is defined before this route tree
def_idx = txt.rfind('function w(', 0, idx)
if def_idx == -1:
    def_idx = txt.rfind('const w=', 0, idx)
print('def_idx:', def_idx)
print(txt[def_idx:def_idx+600])
