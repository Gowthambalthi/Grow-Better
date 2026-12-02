with open('data/volumelens_dump/assets/CustomScanner-ReHwZ8FH.js', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('function Qr')
print(text[idx+2400:idx+3500])
