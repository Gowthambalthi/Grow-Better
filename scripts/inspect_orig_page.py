with open('data/orig_board.html', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('<div class="page">')
idx_end = text.find('<footer', idx)
if idx_end == -1:
    idx_end = text.find('</div', idx + 1000)
print('Page section length:', idx_end - idx)
print(text[idx:idx+2000])
