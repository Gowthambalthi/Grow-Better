txt = open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8').read()
idx = 107796
start = txt.rfind('function Ia()', 0, idx)
print(txt[start:start+1200])
