with open('public/board.html', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('id="view-smart-money"')
if idx != -1:
    print('Found view-smart-money at index', idx)
    print(text[idx:idx+2500])
else:
    print('NOT FOUND')
