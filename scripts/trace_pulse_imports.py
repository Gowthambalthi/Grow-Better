with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re

# Look at the beginning of the file to see imports
print("Beginning of MarketPulse:")
print(text[:1500])

# Look for hooks or functions returning data like useQuery, getTopMovers, etc.
hooks = set(re.findall(r'use[A-Z][a-zA-Z0-9]+', text))
print("\nHooks used:", hooks)
