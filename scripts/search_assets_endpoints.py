import os, re

assets_dir = 'data/volumelens_dump/assets'
found = {}
for f in os.listdir(assets_dir):
    if f.endswith('.js'):
        path = os.path.join(assets_dir, f)
        with open(path, 'r', encoding='utf-8', errors='ignore') as fp:
            content = fp.read()
            # find string patterns that look like API routes
            matches = re.findall(r'["\'](/api/[^"\']+|/orderflow[^"\']+|/chart[^"\']+)["\']', content)
            if matches:
                found[f] = set(matches)

for f, ep in found.items():
    print(f"=== {f} ===")
    for e in sorted(ep):
        if any(k in e.lower() for k in ['delta', 'orderflow', 'candle', 'chart', 'flow', 'footprint']):
            print("  ", e)
