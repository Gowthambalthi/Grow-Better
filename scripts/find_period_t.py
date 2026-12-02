with open('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'r', encoding='utf-8') as f:
    js = f.read()

import re
idx = js.find('trailBack')
print("Snippet around trailBack:")
print(js[max(0, idx - 1000): min(len(js), idx + 200)])
