txt = open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8').read()
start = txt.find('function Ia()')
print(txt[start+1200:start+2400])
