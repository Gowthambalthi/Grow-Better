import re

with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    code = f.read()

# Find all axios / get requests
calls1 = re.findall(r'get\(([\'"][^\'"]+[\'"])\)', code)
calls2 = re.findall(r'get\((`[^`]+`)\)', code)

print("Exact strings in get calls:")
for c in sorted(set(calls1 + calls2)):
    print(" ", c)
