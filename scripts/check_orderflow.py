import re

with open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8') as f:
    content = f.read()

pattern = r'import\{([^}]+)\}from["\']\./useChartData-CYeGNGEf\.js["\']'
matches = re.findall(pattern, content)
for m in matches:
    print("Imported:", m)

# Also check DEFAULT_PANELS or panel layout
left_matches = re.findall(r'left:\s*\{[^}]*\}', content)
print("left panels:", left_matches[:5])
