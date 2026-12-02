import os
import re

path = 'data/volumelens_dump/assets/Dashboard-C6sAq_Vs.js'
with open(path, 'r', encoding='utf-8') as f:
    code = f.read()

# Let's search for "Top Losers" or "Top Movers" or "APLAPOLLO"
matches = [m.start() for m in re.finditer(r'Top Losers|losers|movers', code, re.IGNORECASE)]
print(f"Matches for losers/movers in Dashboard: {len(matches)}")
for idx in matches[:5]:
    print(code[max(0, idx - 100):min(len(code), idx + 150)])
    print("-" * 50)
