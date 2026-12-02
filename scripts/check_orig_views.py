with open('data/orig_strategies_view.html', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'id=["\']view-', text)]
print('Views found in orig_strategies_view.html:')
for idx in matches:
    print(text[idx:idx+50])
