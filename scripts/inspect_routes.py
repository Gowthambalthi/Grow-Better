with open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8') as f:
    c = f.read()

import re
for m in re.finditer(r'path:\s*"(?:smart-money|order-flow|scanners|order-blocks)"', c):
    idx = m.start()
    print('Route at', idx, ':', repr(c[max(0, idx-20):min(len(c), idx+150)]))
