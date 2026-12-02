with open("data/volumelens_dump/assets/StrategyBuilder-CmGNnUxg.js", "r", encoding="utf-8") as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r'/fno/cc/builder/analyze', text)]
for idx in matches:
    print("ANALYZE CALL:")
    print(text[max(0, idx-200):min(len(text), idx+600)])
    print("="*60)

matches_oc = [m.start() for m in re.finditer(r'/fno/option-chain', text)]
for idx in matches_oc:
    print("OPTION CHAIN CALL:")
    print(text[max(0, idx-200):min(len(text), idx+600)])
    print("="*60)
