import glob
import re

endpoints = set()
for f in glob.glob('data/volumelens_dump/assets/*.js'):
    try:
        with open(f, 'r', encoding='utf-8', errors='ignore') as fp:
            c = fp.read()
            m = re.findall(r'["\'](/(?:api/)?(?:portfolio|broker|funds|holdings|positions|orderflow-trading)[^"\']*)["\']', c)
            for u in m:
                endpoints.add(u)
    except Exception:
        pass

print("Frontend endpoints for portfolio/broker/trading:")
for ep in sorted(endpoints):
    print(ep)
