with open('Server.js', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('volumelens/stock')
print(text[idx-50:idx+1500])
