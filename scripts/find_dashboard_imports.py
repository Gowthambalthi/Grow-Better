import re

with open('data/volumelens_dump/assets/Dashboard-C6sAq_Vs.js', 'r', encoding='utf-8') as f:
    text = f.read()

# Find imports
imports = re.findall(r'import\s*\{?[^}]*\}?\s*from\s*["\']([^"\']+)["\']|import\s*["\']([^"\']+)["\']', text)
print("Imports in Dashboard:")
for imp in imports:
    f = imp[0] or imp[1]
    print(f)
