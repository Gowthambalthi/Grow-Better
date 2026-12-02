txt = open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8').read()
idx = 102453
# search for `w=` or `const w` or `function w`
pos = txt.find('w=', idx)
print('pos:', pos)
print(txt[pos-50:pos+300])
