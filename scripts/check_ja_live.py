with open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8') as f:
    content = f.read()

pos = content.find('function Ja(')
print(content[pos:pos+3500])
