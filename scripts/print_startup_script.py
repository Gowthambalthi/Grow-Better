txt = open('data/volumelens_dump/dashboard.html', 'r', encoding='utf-8').read()
idx = txt.find('volumelens_theme')
print(txt[idx-50:idx+400])
