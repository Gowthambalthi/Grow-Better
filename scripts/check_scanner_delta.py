with open('public/custom-scanner.html', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'delta', text, re.IGNORECASE)]
for idx in matches:
    print('--- custom-scanner.html ---')
    print(text[max(0, idx-60):min(len(text), idx+140)])
