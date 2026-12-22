with open('data/volumelens_dump/assets/CustomScanner-ReHwZ8FH.js', 'r', encoding='utf-8') as f:
    text = f.read()

import json, re

# Find Oe = [...]
start = text.find('const Oe=[')
end = text.find('];', start)
oe_code = text[start+9:end+1]

# Extract all preset scanners
scanner_matches = re.findall(r'\{id:"([a-zA-Z0-9_]+)",name:"([^"]+)",[^}]*filters:(\[[^\]]+\])', text)
print(f"Total preset scanners found: {len(scanner_matches)}")
for sid, name, flt in scanner_matches:
    print(f"ID: {sid} | Name: {name} | Filters: {flt}")
