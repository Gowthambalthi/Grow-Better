with open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'Core Bluechips', text)]
print('Matches for Core Bluechips in OrderFlowV2:', len(matches))
for idx in matches:
    print(text[idx-40:idx+200])
