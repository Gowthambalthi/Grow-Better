txt = open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8').read()
start = txt.find('function Ia()')
print(txt[start+2400:start+3600])
