import glob
import re
import os

endpoints = set()
for f in glob.glob('data/volumelens_dump/assets/*.js'):
    with open(f, 'r', encoding='utf-8') as fp:
        c = fp.read()
    matches = re.findall(r'(?:get|post|put|delete|patch)\([\'"`](/[a-zA-Z0-9_\-\?\/=\$\{\}]+)[\'"`]', c)
    for m in matches:
        endpoints.add(m)
    matches2 = re.findall(r'[\'"`](/(?:api|market|auth|watchlist|smart-money|fno|desks|sector-map|news|mentor|custom-scanner|user|broker|chart|orderflow|scalping)[a-zA-Z0-9_\-\?\/=\$\{\}]*)[\'"`]', c)
    for m in matches2:
        endpoints.add(m)

print(f"Total endpoints found: {len(endpoints)}")
for ep in sorted(endpoints):
    print("  ", ep)
