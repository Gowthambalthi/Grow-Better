with open("data/volumelens_dump/assets/StrategyBuilder-CmGNnUxg.js", "r", encoding="utf-8") as f:
    text = f.read()

import re
# Find where the analyze result is unpacked / rendered
# Let's search for properties on the analyze result
props = ["maxProfit", "maxLoss", "breakevens", "netDebit", "netCredit", "payoff", "points", "legs", "greeks", "curve", "pop", "status"]
for p in props:
    matches = [m.start() for m in re.finditer(rf'\b{p}\b', text)]
    print(f"Prop {p}: {len(matches)} occurrences")
    if matches:
        idx = matches[0]
        print(" ", text[max(0, idx-60):min(len(text), idx+150)])

# Find where option chain strikes are rendered
oc_idx = text.find("function be(")
print("\n--- OPTION CHAIN MODAL ---")
print(text[oc_idx:oc_idx+1500])
