with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    text = f.read()

import re

# find where M is imported or defined
# Check the imports at top of file
pos_import = text.find('import{')
pos_import_end = text.find(';import', pos_import)
print("First imports:")
print(text[pos_import:pos_import_end])

# Search for " M=" or ",M=" or "const M=" or "function M("
for m in re.finditer(r'(?:const|let|var)\s+M\b|function\s+M\b', text):
    print("Found M definition:", text[m.start():m.start()+200])

# Check where M is aliased from an import
for m in re.finditer(r'\bas\s+M\b', text):
    print("Found as M:", text[max(0, m.start()-50):m.start()+50])
