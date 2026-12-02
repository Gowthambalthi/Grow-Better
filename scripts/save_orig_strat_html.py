with open('data/orig_board.html', 'r', encoding='utf-8') as f:
    text = f.read()

idx_start = text.find('<div id="view-strategies"')
idx_script = text.find('<script', idx_start)
print('view-strategies HTML length:', idx_script - idx_start)
with open('data/orig_strategies_view.html', 'w', encoding='utf-8') as f_out:
    f_out.write(text[idx_start:idx_script])
print('Saved to data/orig_strategies_view.html')
