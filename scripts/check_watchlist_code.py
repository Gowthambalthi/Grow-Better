with open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8') as f:
    content = f.read()

import re
pos = content.find('watchlist')
print("Found 'watchlist' at:", pos)

matches = list(re.finditer(r'case\s*\"watchlist\":', content))
for m in matches:
    p = m.start()
    print("watchlist case:", content[p:p+500])
