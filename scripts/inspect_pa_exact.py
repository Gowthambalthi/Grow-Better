txt = open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8').read()
idx = txt.find('Pa=()=>')
print('Pa at', idx)
print(txt[idx:idx+450])
