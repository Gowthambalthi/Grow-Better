import re
import json

with open('data/volumelens_dump/assets/CustomScanner-ReHwZ8FH.js', 'r', encoding='utf-8') as f:
    text = f.read()

# Search for presets array: [{id:"volume_breakout"...}]
pos = text.find('[{id:"volume_breakout"')
if pos != -1:
    end = text.find('}]', pos)
    print("Found presets at", pos)
    # let's grab a few thousand characters
    chunk = text[pos:pos+12000]
    
    # parse out individual preset definitions
    presets = re.findall(r'\{id:\"([^\"]+)\",name:\"([^\"]+)\",description:\"([^\"]+)\"[^}]*filters:(\[[^\]]+\])', text)
    print(f"Total presets extracted: {len(presets)}\n")
    for pid, name, desc, flts in presets:
        print(f"=== {name} ({pid}) ===")
        print(f"Desc: {desc}")
        print(f"Filters: {flts}\n")
