with open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8') as f:
    text = f.read()

pos = text.find('function ls(e){return{gainers:')
print("function ls:", text[pos:pos+400])
