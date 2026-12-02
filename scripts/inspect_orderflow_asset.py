import re

with open('data/volumelens_dump/assets/OrderFlow-79MJWPzI.js', 'r', encoding='utf-8', errors='ignore') as f:
    code = f.read()

# Find any fetch, axios, or api calls
calls = re.findall(r'(\w+\.(?:get|post|put|delete|fetch)\([^\)]+\)|fetch\([^\)]+\))', code)
print("=== Network calls in OrderFlow ===")
for c in set(calls):
    print(c[:120])

# Find mentions of delta or cvd
print("\n=== Delta occurrences in OrderFlow ===")
matches = [m.start() for m in re.finditer(r'delta', code, re.IGNORECASE)]
for idx in matches[:10]:
    print(code[max(0, idx-50):min(len(code), idx+100)])
    print("-" * 40)
