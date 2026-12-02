with open('public/custom-scanner.html', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('delta-bar-fill')
print(text[idx-400:idx+600])
