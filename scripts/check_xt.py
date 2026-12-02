with open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('xt=')
while idx != -1:
    print('xt= at', idx)
    print(text[idx:idx+300])
    idx = text.find('xt=', idx+1)
