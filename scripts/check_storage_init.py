with open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('ofv2_panels_v3')
print(text[idx-200:idx+600])
