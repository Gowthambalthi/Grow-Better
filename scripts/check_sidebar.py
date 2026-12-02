with open('public/board.html', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('class="sidebar-nav"')
print(text[idx:idx+500])
