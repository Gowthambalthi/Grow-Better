with open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'\bwlp-[a-zA-Z0-9_-]+', text)]
print('Matches in OrderFlowV2:', len(matches))
classes = set(re.findall(r'\bwlp-[a-zA-Z0-9_-]+', text))
print('Distinct classes:', sorted(classes))
