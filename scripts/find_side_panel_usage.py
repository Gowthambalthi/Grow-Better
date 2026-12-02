txt = open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8').read()
import re
for m in re.finditer(r'jsx\(\$a|jsxs\(\$a', txt):
    idx = m.start()
    print("ChartSidePanel usage at", idx, ":", txt[idx:idx+300])
