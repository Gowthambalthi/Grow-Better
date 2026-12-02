txt = open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8').read()
idx = 101002
def_idx = txt.rfind('ae=', 0, idx)
print('ae at', def_idx)
print(txt[def_idx:def_idx+400])
