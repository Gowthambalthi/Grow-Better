with open('data/volumelens_dump/assets/CustomScanner-ReHwZ8FH.js', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('No stocks matched your filters')
print(text[idx-100:idx+350])
