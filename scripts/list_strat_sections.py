with open('data/orig_strategies_view.html', 'r', encoding='utf-8') as f:
    text = f.read()

import re
headers = re.findall(r'<div class=["\']section-title["\'][^>]*>(.*?)</div>', text, re.DOTALL)
print('Sections inside view-strategies:')
for h in headers:
    clean = re.sub(r'<[^>]+>', ' ', h).strip()
    print(' -', re.sub(r'\s+', ' ', clean))
