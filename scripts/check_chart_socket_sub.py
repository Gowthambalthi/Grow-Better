with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'\.emit\(["\'](?:join|sub)', text)]
print('Matches for .emit("join or sub:', len(matches))
for m in matches:
    end = text.find(')', m)
    print(text[m:end+1])
