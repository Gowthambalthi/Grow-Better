with open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('Pa=Ht')
print(text[idx-400:idx+100])
