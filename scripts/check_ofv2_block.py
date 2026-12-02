with open('data/volumelens_dump/dashboard.html', 'r', encoding='utf-8') as f:
    text = f.read()

idx = 106259
print(text[idx-100:idx+1500])
