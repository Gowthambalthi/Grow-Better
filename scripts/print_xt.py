txt = open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8').read()
idx = txt.find('xt=')
if idx == -1:
    idx = txt.find('const xt=')
print('xt at', idx)
print(txt[idx:idx+1500])
