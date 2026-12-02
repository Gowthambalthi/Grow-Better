with open('public/board.html', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('<main class="main-content">')
print(text[idx:idx+1500])
