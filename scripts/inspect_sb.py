with open("data/volumelens_dump/assets/StrategyBuilder-CmGNnUxg.js", "r", encoding="utf-8") as f:
    text = f.read()

import re
matches = re.findall(r'["\'](/[^"\']+)["\']', text)
print("Endpoints in StrategyBuilder-CmGNnUxg.js:")
for m in sorted(set(matches)):
    if any(k in m for k in ['fno', 'api', 'position', 'virtual', 'strategy', 'builder', 'option']):
        print(" ", m)

# Find all occurrences of axios or fetch calls
calls = re.findall(r'(?:axios|http|api|Xe|K|Ss|ie)\.(?:get|post|put|delete)\([^)]+\)', text)
print("API calls:")
for c in calls[:10]:
    print(" ", c)
