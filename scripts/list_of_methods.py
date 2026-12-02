with open('backend_py/engine/orderflow_engine.py', 'r', encoding='utf-8') as f:
    text = f.read()

import re
matches = re.findall(r'def [a-zA-Z0-9_]+\(', text)
print('Methods in OrderflowEngine:')
for m in matches:
    print(' -', m)
