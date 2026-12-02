with open('public/js/scalping-app.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'delta', text, re.IGNORECASE)]
for idx in matches[:10]:
    print('--- scalping-app.js ---')
    print(text[max(0, idx-60):min(len(text), idx+140)])
