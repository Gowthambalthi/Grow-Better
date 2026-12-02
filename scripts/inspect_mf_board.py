with open('data/volumelens_dump/assets/MoneyFlow-DXKiMZjc.js', 'r', encoding='utf-8') as f:
    js = f.read()

import re
# Let's search for board rendering
print("=== MONEY FLOW SEARCH ===")
# Search for board properties
for prop in ['sectors', 'stocks', 'order', 'lists', 'market', 'narr', 'treemap', 'grid', 'cards']:
    matches = len(re.findall(rf'board\.{prop}\b', js))
    print(f"board.{prop}: {matches} matches")

# Search for main component return
for m in re.finditer(r'function\s+([A-Z][a-zA-Z0-9_]*)\s*\([^)]*\)\s*\{', js):
    name = m.group(1)
    if 'Flow' in name or 'Board' in name or 'Map' in name:
        print("Component:", name, "at", m.start())
