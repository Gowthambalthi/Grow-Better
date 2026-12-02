import os
import re

api_urls = set()
assets_dir = 'data/volumelens_dump/assets'
for f in os.listdir(assets_dir):
    if f.endswith('.js'):
        path = os.path.join(assets_dir, f)
        with open(path, 'r', encoding='utf-8') as fp:
            text = fp.read()
            matches = re.findall(r'(?:get|post|put|delete|fetch)\([`\'\"]([^`\'\"]+)[\'`\"]', text)
            for m in matches:
                if any(x in m for x in ['market', 'api', 'scan', 'delivery', 'orderflow', 'chart']):
                    api_urls.add(m)

print("More API endpoints found:", len(api_urls))
for u in sorted(api_urls):
    print("  ->", u)
