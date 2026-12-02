with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re

# find all occurrences of fetch( or axios
print("Fetch calls:")
for m in re.finditer(r'fetch\s*\(', text):
    start = m.start()
    print(text[start:start+150])

print("\nApi urls:")
print(set(re.findall(r'[\'\"`](/api[^\'\"`]+)[\'\"`]', text)))
