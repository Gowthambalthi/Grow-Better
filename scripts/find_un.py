with open('data/volumelens_dump/assets/OrderBlocks-D09uk4Io.js', encoding='utf-8') as f:
    c = f.read()

idx = c.find('function un(')
print(c[idx:idx+1200])
