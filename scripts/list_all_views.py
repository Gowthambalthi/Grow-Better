with open('public/board.html', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'<section class="view"', text)]
print('Total view sections:', len(matches))
for idx in matches:
    print('---')
    print(text[idx:idx+250])
