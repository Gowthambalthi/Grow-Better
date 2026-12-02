with open('data/volumelens_dump/assets/DeepResearch-cuIOTnmr.js', encoding='utf-8') as f:
    c = f.read()

target = 'className:"sticky top-0 z-40 bg-slate-900/95 backdrop-blur border-b border-slate-700/50 px-3 sm:px-6 py-3 sm:py-4"'
replacement = 'className:`${r?"relative":"sticky top-0"} z-40 bg-slate-900/95 backdrop-blur border-b border-slate-700/50 px-3 sm:px-6 py-3 sm:py-4`'

if target in c:
    new_c = c.replace(target, replacement, 1)
    # Also make mini-bar solid
    mini_target = 'className:"sticky top-0 z-50 bg-slate-900/95 backdrop-blur border-b border-slate-700/50 px-3 py-2.5 -mx-3 sm:-mx-6 lg:-mx-8"'
    mini_replacement = 'className:"sticky top-0 z-50 bg-slate-900 shadow-2xl border-b border-slate-700 px-3 py-2.5 -mx-3 sm:-mx-6 lg:-mx-8"'
    if mini_target in new_c:
        new_c = new_c.replace(mini_target, mini_replacement, 1)
        print('Patched both search header and mini-bar!')
    else:
        print('Patched search header only!')
    with open('data/volumelens_dump/assets/DeepResearch-cuIOTnmr.js', 'w', encoding='utf-8') as f:
        f.write(new_c)
else:
    print('Target not found in DeepResearch!')
