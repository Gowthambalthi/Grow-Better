txt = open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8').read()
idx = txt.rfind('return e.js')
print("return at", idx)
print(txt[idx:idx+2000])
