import json
import re

with open('data/news/top5_catalysts_verified.json', 'r', encoding='utf-8') as f:
    d = json.load(f)

for c in d.get('catalysts', []):
    u = c.get('url') or c.get('pdfUrl') or c.get('link')
    if not u and c.get('id') and 'http' in c['id']:
        m = re.search(r'(https?://[^\s"\']+)', c['id'])
        if m:
            u = m.group(1)
    if u and isinstance(u, str):
        u = u.strip()
        if u.startswith('BSE:http'):
            u = u[4:]
        if u.startswith('NSE:http'):
            u = u[4:]
        c['url'] = u
        c['pdfUrl'] = u

with open('data/news/top5_catalysts_verified.json', 'w', encoding='utf-8') as f:
    json.dump(d, f, indent=2)

print('Successfully sanitized URLs in top5_catalysts_verified.json')
