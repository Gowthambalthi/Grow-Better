txt = open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8').read()
start = txt.find('function Ia()')
print(txt[start+3600:start+4800])
