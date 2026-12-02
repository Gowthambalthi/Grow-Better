with open('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'r', encoding='utf-8') as f:
    js = f.read()

# Let's search for how `overview` properties are accessed in SectorMap:
import re
print("Properties accessed on overview:")
prop_matches = set(re.findall(r'overview\.([a-zA-Z0-9_]+)', js))
print(prop_matches)

print("\nProperties accessed on sector object:")
# look for sectors.map or sector.
sector_props = set(re.findall(r'(?:sector|s)\.([a-zA-Z0-9_]+)', js))
print([p for p in sector_props if len(p) > 2 and p not in ['map', 'filter', 'forEach', 'length', 'slice', 'find', 'reduce']])

# Let's inspect the canvas drawing in SectorMap
canvas_matches = [m.start() for m in re.finditer(r'<canvas', js)]
print("\nCanvas matches in SectorMap:", len(canvas_matches))
for idx in canvas_matches:
    print("--- Canvas snippet ---")
    print(js[max(0, idx - 400): min(len(js), idx + 1000)])
