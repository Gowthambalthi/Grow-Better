with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    text = f.read()

pos_ga = 71395
ga_code = text[pos_ga:]

import re

for call_name in ['te(', 'w(', 'W(', 'ae(', 'O(', 'te (']:
    print(f"\n--- Calls to {call_name} ---")
    for m in re.finditer(re.escape(call_name), ga_code):
        idx = m.start()
        print(ga_code[max(0, idx - 100):min(len(ga_code), idx + 200)])
