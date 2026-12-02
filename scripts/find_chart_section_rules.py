with open('data/volumelens_dump/dashboard.html', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'chart-section|orderflow-pro-container', text)]
print(f'Matches: {len(matches)}')
for idx in matches:
    print('--- MATCH AT', idx)
    print(text[max(0, idx-60):min(len(text), idx+180)])
