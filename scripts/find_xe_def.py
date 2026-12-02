txt = open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8').read()
idx = 39359
start = txt.rfind('Xe', 0, idx)
print(txt[start-100:start+200])
