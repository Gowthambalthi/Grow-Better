txt = open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8').read()
import re
for m in re.finditer(r'ofv2-col|ofv2-main|ofv2-body|ofv2-workspace', txt):
    idx = m.start()
    print("Found at", idx, ":", txt[max(0, idx-50):idx+150])
