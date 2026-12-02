with open('public/board.html', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('function renderStrategyShowdown(')
print(text[idx:idx+2500])
