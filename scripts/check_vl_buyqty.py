with open('common/market/volumeLensEngine.js', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('const buyQty =')
print(text[idx-50:idx+600])
