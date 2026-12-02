txt = open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8').read()
import re
for m in re.finditer(r'DrawingToolbar|da,', txt):
    idx = m.start()
    print("DrawingToolbar at", idx, ":", txt[max(0, idx-50):idx+250])
