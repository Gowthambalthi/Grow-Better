with open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8') as f:
    content = f.read()

import re
m = re.search(r'const\s+Ja\b|function\s+Ja\b', content)
if m:
    pos = m.start()
    print("Ja definition:", content[pos:pos+1500])
else:
    # Let's search where Ja is defined
    idx = content.find('Ja=')
    print("Ja= at:", idx)
    print(content[idx:idx+1500])
