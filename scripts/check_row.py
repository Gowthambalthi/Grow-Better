with open('data/volumelens_dump/dashboard.html', 'r', encoding='utf-8') as f:
    text = f.read()

idx = 111000
print(text[idx-200:idx+1500])
