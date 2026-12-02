import re
import json

with open('data/volumelens_dump/assets/CustomScanner-ReHwZ8FH.js', 'r', encoding='utf-8') as f:
    text = f.read()

idx_oe = text.find('Oe=[')
idx_oe_end = text.find('];', idx_oe)
oe_text = text[idx_oe+3:idx_oe_end+1]

# Find all filter objects in presets
filters = re.findall(r'\{type:"([^"]+)",operator:"([^"]+)",value:([^}]+)\}', oe_text)
filter_specs = {}
for ftype, op, val in filters:
    if ftype not in filter_specs:
        filter_specs[ftype] = []
    filter_specs[ftype].append((op, val))

for ft, instances in sorted(filter_specs.items()):
    print(f"{ft}: {instances}")
