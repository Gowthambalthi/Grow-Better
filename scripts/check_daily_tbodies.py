with open('public/board.html', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'dailyHistoryTbody|byStrategyTbody|callRowsTbody', text)]
print('Matches:', len(matches))
for idx in matches:
    print('---')
    print(text[max(0, idx-50):min(len(text), idx+150)].replace('\n', ' '))
