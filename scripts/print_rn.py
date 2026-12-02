txt = open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8').read()
idx = txt.find('const rn=')
if idx == -1:
    idx = txt.find('function rn(')
print('rn at', idx)
print(txt[idx:idx+2500])
