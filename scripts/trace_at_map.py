import re

with open('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'r', encoding='utf-8') as f:
    text = f.read()

pos = text.find('at.map(')
print("Context of at.map:")
print(text[max(0, pos-200):pos+300])

for match in re.finditer(r'([a-zA-Z0-9_,]+ as at\b|const at\b|let at\b|var at\b)', text):
    print(match.group(0))

for match in re.finditer(r'(\w+)\s*=\s*\[\{label:', text):
    print("label array:", match.group(1), text[match.start():match.start()+500])
