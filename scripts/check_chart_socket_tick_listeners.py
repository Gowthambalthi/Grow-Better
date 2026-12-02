with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'\.on\(["\'](?:shared-tick|zerodha-tick|tick)', text)]
print('Matches for .on("tick... in useChartData:', len(matches))
for m in matches:
    end = text.find(')', m)
    print(text[m:end+80])
