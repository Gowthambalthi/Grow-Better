with open('public/board.html', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'id=["\']showdownTbody["\']', text)]
print('showdownTbody HTML element matches:', matches)
if matches:
    for idx in matches:
        print(text[max(0, idx-400):min(len(text), idx+200)])
else:
    print('HTML element showdownTbody NOT found in board.html')
