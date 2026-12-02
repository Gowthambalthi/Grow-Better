with open('public/board.html', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'smart-money|smartMoney|loadMf|loadSmartMoney', text, re.IGNORECASE)]
print(f"Total occurrences: {len(matches)}")
for idx in matches[:10]:
    snippet = text[max(0, idx-50):min(len(text), idx+150)].replace('\n', ' ')
    print(f"At {idx}: {snippet}")
