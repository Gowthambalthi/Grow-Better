with open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'case\s*["\']watchlist["\']', text)]
print('Matches for case "watchlist":', len(matches))
for idx in matches:
    print(text[idx-50:idx+250])
