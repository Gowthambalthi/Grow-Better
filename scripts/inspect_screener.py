with open('backend_py/engine/screener_engine.py', 'r', encoding='utf-8') as f:
    c = f.read()

import re
for m in re.finditer(r'52.*high|high52|week52', c, re.IGNORECASE):
    idx = m.start()
    print('Match at', idx, repr(c[max(0, idx-40):min(len(c), idx+100)]))
