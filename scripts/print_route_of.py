txt = open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8').read()
idx = 102453
# search for `path:"order-flow"`
pos = txt.find('path:"order-flow"', idx)
print('path:order-flow at', pos)
# print 500 chars before and after pos
print(txt[pos-200:pos+300])
