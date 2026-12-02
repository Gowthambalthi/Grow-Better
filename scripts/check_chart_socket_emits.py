with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'\.emit\([\"\']', text)]
print('Matches for .emit(" in useChartData:', len(matches))
emits = set()
for m in matches:
    end = text.find(')', m)
    emit_call = text[m:end+1]
    emits.add(emit_call[:60])

for em in sorted(emits)[:25]:
    print(em)
