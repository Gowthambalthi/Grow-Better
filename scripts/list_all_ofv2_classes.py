txt = open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8').read()
import re
classes = sorted(set(re.findall(r'className:\"([^\"]*ofv2[^\"]*)\"', txt)))
print("All ofv2 classes:")
for c in classes:
    print(c)
