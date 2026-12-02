with open('public/board.html', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'<main', text)]
for idx in matches:
    print('main tag at:', idx)
    print(text[idx:idx+300])
