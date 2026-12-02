import re

from scripts.test_filters_dict import FILTERS_DICT, flat_ids

with open('data/volumelens_dump/assets/CustomScanner-ReHwZ8FH.js', 'r', encoding='utf-8') as f:
    text = f.read()

idx_oe = text.find('Oe=[')
idx_oe_end = text.find('];', idx_oe)
oe_text = text[idx_oe+3:idx_oe_end+1]
filters = re.findall(r'type:"([^"]+)"', oe_text)
needed = set(filters)

missing = needed - flat_ids
print("Missing filters:", missing)
if not missing:
    print("SUCCESS: All 100% of required filter IDs are defined!")
