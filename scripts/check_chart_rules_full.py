with open('data/volumelens_dump/dashboard.html', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('/* Educational Tooltip Callout')
print(text[idx:idx+2500])
