with open("data/volumelens_dump/assets/FnOStrategyBuilder-Dt8vNdsz.js", "r", encoding="utf-8") as f:
    text = f.read()

import re
# Find all occurrences of http, fetch, api, or url patterns
print("Length:", len(text))
for m in re.finditer(r'(?:fetch|get|post|axios|url|endpoint|route|api|\.get|\.post)', text):
    snippet = text[max(0, m.start()-50):min(len(text), m.end()+120)]
    print(snippet)
    print("="*50)
