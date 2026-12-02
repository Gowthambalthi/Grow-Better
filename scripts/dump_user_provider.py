with open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8') as f:
    text = f.read()

pos = text.find('kt.Provider')
print("Snippet before kt.Provider:")
print(text[max(0, pos-1500):pos])
