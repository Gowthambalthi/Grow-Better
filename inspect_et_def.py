with open('data/volumelens_dump/assets/CustomScanner-ReHwZ8FH.js', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('ds=l.useRef(null);')
print(text[idx-500:idx])
