with open('data/volumelens_dump/assets/OrderBlocks-D09uk4Io.js', 'r', encoding='utf-8') as f:
    code = f.read()

import re
classes = set(re.findall(r'obk-[a-zA-Z0-9_\-]+', code))
print('Total obk- classes found:', len(classes))
for c in sorted(classes):
    print(c)
