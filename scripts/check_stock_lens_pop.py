with open('public/stock-lens.html', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'snap-delta|of-net-delta', text)]
for idx in matches:
    print('--- stock-lens.html ---')
    print(text[max(0, idx-50):min(len(text), idx+300)])
