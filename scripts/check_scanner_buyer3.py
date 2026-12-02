with open('public/custom-scanner.html', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('${buyer}%')
print(text[idx-1200:idx])
