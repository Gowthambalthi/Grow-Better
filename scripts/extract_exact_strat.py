with open('data/orig_strategies_view.html', 'r', encoding='utf-8') as f:
    text = f.read()

idx_strat = text.find('id="view-strategies"')
idx_port = text.find('id="view-portfolio"')
tag_start = text.rfind('<', 0, idx_strat)
tag_end = text.rfind('<', 0, idx_port)

strat_html = text[tag_start:tag_end].strip()
print('Extracted length:', len(strat_html))
print('Starts with:', strat_html[:150])
print('Ends with:', strat_html[-150:])
with open('data/exact_view_strategies.html', 'w', encoding='utf-8') as f_out:
    f_out.write(strat_html)
