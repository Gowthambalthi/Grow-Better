with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    content = f.read()

import re
matches = list(re.finditer(r'\bZs\b', content))
print(f"Total occurrences of Zs: {len(matches)}")
for m in matches[:10]:
    p = m.start()
    print("Match:", content[max(0, p-60):min(len(content), p+60)])
