with open('public/board.html', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = re.findall(r'<a class="nav-item[^"]*"[^>]+>', text)
for m in matches:
    print(m)
