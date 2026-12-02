import re

with open('data/volumelens_dump/assets/StockActions-BmpWC5J1.js', 'r', encoding='utf-8') as f:
    c = f.read()

# Find all endpoints
endpoints = set(re.findall(r'[\'"`](/[a-zA-Z0-9_\-\?\/=\$\{\}]+)[\'"`]', c))
print('Total endpoints found:', len(endpoints))
for ep in sorted(endpoints):
    print('  ', ep)

# Find all modals and features rendered
print('\nComponent matches:')
for m in re.finditer(r'function ([a-zA-Z0-9_]+)\(', c):
    print('  Function:', m.group(1))
