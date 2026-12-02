with open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8') as f:
    code = f.read()

import re
pos = code.find('data:ie')
print(code[max(0, pos-200):pos+400])
