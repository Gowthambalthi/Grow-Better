with open('data/volumelens_dump/assets/OrderBlocks-D09uk4Io.js', encoding='utf-8') as f:
    c = f.read()

import re
matches = list(re.finditer(r'by\s*[:=]', c))
for m in matches:
    print(c[m.start()-50:m.end()+150])
    print('='*50)
