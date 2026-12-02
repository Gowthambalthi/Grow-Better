import re
with open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8') as f:
    text = f.read()

paths = re.findall(r'path:"([^"]+)"', text)
print("Unique paths count:", len(set(paths)))
for p in sorted(set(paths)):
    print(p)
