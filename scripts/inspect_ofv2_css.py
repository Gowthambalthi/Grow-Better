txt = open('data/volumelens_dump/assets/index-G_0qaS6N.css', 'r', encoding='utf-8').read()
idx = txt.find('.ofv2')
print("idx:", idx)
print(txt[idx:idx+1500])
