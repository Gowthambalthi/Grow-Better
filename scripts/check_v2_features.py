txt = open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8').read()
import re

elements = [
    'AI ON',
    'AI Mentor',
    'AI Analysis',
    'AI Market Eye',
    'DeepView',
    'pinnedSymbols',
    'pinned',
    'Volume / Delta',
    'Patterns',
    'DrawingToolbar'
]

for el in elements:
    found = el in txt
    print(f"'{el}': {found}")
