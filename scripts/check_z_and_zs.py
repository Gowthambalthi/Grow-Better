with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    content = f.read()

pos = 911491
end_pos = pos + 13182
tv_code = content[pos:end_pos]

import re
for m in re.finditer(r'z\.current\s*=', tv_code):
    p = m.start()
    print("z.current set at:", tv_code[p-30:p+50])

for m in re.finditer(r'function\s+Zs\b|const\s+Zs\b|let\s+Zs\b', content):
    p = m.start()
    print("Zs definition:", content[p:p+300])
