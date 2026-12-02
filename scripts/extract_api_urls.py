import os
import re

api_urls = set()
assets_dir = 'data/volumelens_dump/assets'
for f in os.listdir(assets_dir):
    if f.endswith('.js'):
        path = os.path.join(assets_dir, f)
        with open(path, 'r', encoding='utf-8') as fp:
            text = fp.read()
            matches = re.findall(r'[\'\"`]((?:/api/|/market/)[a-zA-Z0-9_\-\/\:]+)[\'\"`]', text)
            for m in matches:
                api_urls.add(m)

print("Total API/Market URLs found:", len(api_urls))
for u in sorted(api_urls):
    print("  ->", u)
