with open('data/volumelens_dump/dashboard.html', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'\.nexus-top-bar', text)]
print('Matches for .nexus-top-bar:', len(matches))
for idx in matches:
    print('--- MATCH AT', idx)
    print(text[max(0, idx-30):min(len(text), idx+120)])
