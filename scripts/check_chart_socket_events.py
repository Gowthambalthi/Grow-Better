with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'\.on\([\"\']', text)]
print('Matches for .on(" in useChartData:', len(matches))
events = set()
for m in matches:
    end = text.find(')', m)
    event_call = text[m:end+1]
    events.add(event_call[:50])

for ev in sorted(events)[:25]:
    print(ev)
