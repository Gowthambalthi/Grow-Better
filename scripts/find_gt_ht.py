txt = open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8').read()
idx = 101002
def_idx = txt.rfind('Gt=', 0, idx)
print('Gt at', def_idx, ':', txt[def_idx:def_idx+200])
def_idx2 = txt.rfind('Ht=', 0, idx)
print('Ht at', def_idx2, ':', txt[def_idx2:def_idx2+200])
