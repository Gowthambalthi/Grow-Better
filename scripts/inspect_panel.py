with open('data/volumelens_dump/assets/StockActions-BmpWC5J1.js', 'r', encoding='utf-8') as f:
    s = f.read()

pos = s.find('function at(')
if pos != -1:
    print(s[pos:pos+600])
else:
    pos = s.find('at=')
    print(s[max(0, pos-50):pos+600])
