import re

content = open('data/volumelens_dump/assets/DeepViewReport-CAqFyFS9.js', 'r', encoding='utf-8').read()
matches = set(re.findall(r'className:"([^"]+)"', content))
print("Total classes:", len(matches))
for c in sorted(matches):
    if any(k in c for k in ['bg-', 'text-', 'border-', 'table', 'peer', 'modal', 'panel', 'surface']):
        print(c)
