with open('data/volumelens_dump/assets/SmartMoney-v3.js', 'r', encoding='utf-8') as f:
    c = f.read()

for p in [15482, 15713, 28475]:
    print(f'=== Pos {p} ===')
    print(repr(c[p-30:p+200]))
