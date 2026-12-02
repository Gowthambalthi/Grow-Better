txt = open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8').read()
idx = 51212
start = txt.rfind('Wt=', 0, idx)
if start == -1:
    start = txt.rfind('const Wt', 0, idx)
print('Wt at', start)
print(txt[start:start+250])
