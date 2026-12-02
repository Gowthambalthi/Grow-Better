txt = open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8').read()
import re
classes = set(re.findall(r'className:\"([^\"]+)\"', txt))
print("Total classes in OrderFlowV2:", len(classes))
for c in sorted(classes)[:40]:
    print(c)
