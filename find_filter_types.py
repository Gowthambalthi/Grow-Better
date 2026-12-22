with open('data/volumelens_dump/assets/CustomScanner-ReHwZ8FH.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
# Find all filter types in Oe
preset_filter_types = set(re.findall(r'type:"([a-zA-Z0-9_]+)"', text))
print("Preset filter types in JS:", len(preset_filter_types))
for ft in sorted(preset_filter_types):
    print("  ", ft)
