with open('data/volumelens_dump/assets/OrderBlocks-D09uk4Io.js', encoding='utf-8') as f:
    c = f.read()

idx = c.find('obk-scroll')
print(c[max(0, idx-3000):max(0, idx-1500)])
