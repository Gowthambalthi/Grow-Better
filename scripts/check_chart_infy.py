with open('data/volumelens_dump/chart_INFY.html', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'<style', text)]
for idx in matches:
    end = text.find('</style>', idx)
    print('--- STYLE TAG ---')
    print(text[idx:min(end+8, idx+500)])
