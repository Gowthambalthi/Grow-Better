with open('public/board.html', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('renderStrategyShowdown')
print(text[idx:idx+2000])
