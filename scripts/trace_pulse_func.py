with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re

# find 'Top Movers universe' and look before it for the component definition and states
pos = text.find('"Top Movers universe"')
func_start = text.rfind('function', 0, pos)
print("Function start to pos (first 2000 chars):")
print(text[func_start:func_start + 2500])
