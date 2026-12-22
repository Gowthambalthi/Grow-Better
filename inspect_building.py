with open('data/volumelens_dump/assets/CustomScanner-ReHwZ8FH.js', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('_("building")')
print(text[idx-400:idx+300])
