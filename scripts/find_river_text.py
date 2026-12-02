with open('data/volumelens_dump/assets/MoneyFlow-DXKiMZjc.js', 'r', encoding='utf-8') as f:
    js = f.read()

# Let's search inside ws class (between 8290 and 30000) for fillText
import re
for m in re.finditer(r'fillText', js[:30000]):
    idx = m.start()
    print('fillText at', idx, ':', js[max(0, idx - 80): min(len(js), idx + 150)])
