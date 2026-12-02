with open('data/volumelens_dump/assets/MoneyFlow-DXKiMZjc.js', 'r', encoding='utf-8') as f:
    js = f.read()

import re
idx = js.find('m.board')
while idx != -1:
    print("m.board at:", idx)
    print(js[max(0, idx - 100): min(len(js), idx + 200)])
    print("="*40)
    idx = js.find('m.board', idx + 1)
