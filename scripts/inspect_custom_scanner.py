with open('data/volumelens_dump/assets/CustomScanner-ReHwZ8FH.js', 'r', encoding='utf-8') as f:
    text = f.read()

pos = text.find('function Pl')
if pos != -1:
    print(text[pos:pos+1500])
