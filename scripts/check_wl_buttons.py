with open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'Watchlist|p_wl', text)]
print('Matches for Watchlist/p_wl in OrderFlowV2:', len(matches))
for idx in matches[:10]:
    print('--- MATCH AT', idx)
    print(text[max(0, idx-40):min(len(text), idx+140)])
