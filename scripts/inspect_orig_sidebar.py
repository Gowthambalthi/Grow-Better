with open('data/orig_board.html', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('<aside class="sidebar"')
idx_end = text.find('</aside>', idx)
print(text[idx:idx_end+8])
