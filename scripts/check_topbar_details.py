with open('data/volumelens_dump/dashboard.html', 'r', encoding='utf-8') as f:
    text = f.read()

idx = 114200
print(text[idx:idx+1500])

idx2 = 116700
print(text[idx2:idx2+1000])
