with open('data/volumelens_dump/dashboard.html', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'(?:^|[,\s\}])\.ofv2(?=[,\s\{])', text)]
print('Matches for .ofv2 selector in dashboard.html:', len(matches))
for idx in matches:
    print('--- MATCH AT', idx)
    print(text[max(0, idx-40):min(len(text), idx+100)])
