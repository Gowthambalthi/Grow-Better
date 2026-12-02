txt = open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8').read()
idx = 44890
start = txt.rfind('he=', 0, idx)
print('he at', start)
print(txt[start:start+200])
