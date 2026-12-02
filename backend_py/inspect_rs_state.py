with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    content = f.read()

rs_slice = content[3976:30000]
import re
# find where _ is referenced in rs_slice
for m in re.finditer(r'\b_\b', rs_slice):
    idx = m.start()
    print('Occurrence at', idx, ':', rs_slice[max(0, idx - 40):idx + 100])
