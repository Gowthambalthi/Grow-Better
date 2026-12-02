with open('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'r', encoding='utf-8') as f:
    code = f.read()

import re

# Check overview accesses
pos_ov = code.find('/sector-map/overview')
print('Overview fetch at:', pos_ov)
print(code[pos_ov-100:pos_ov+1000])
