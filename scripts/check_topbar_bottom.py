with open('data/volumelens_dump/dashboard.html', 'r', encoding='utf-8') as f:
    dash = f.read()

import re
matches = [m.start() for m in re.finditer(r'--nexus-topbar-bottom|--nexus-ohlc-h', dash)]
print('Matches in dashboard.html:', len(matches))
for idx in matches:
    print('--- MATCH AT', idx)
    print(dash[max(0, idx-50):min(len(dash), idx+150)])
