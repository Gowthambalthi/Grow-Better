with open('public/board.html', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('view-strategies')
if idx != -1:
    print('Found view-strategies at index', idx)
    print(text[max(0, idx-100):min(len(text), idx+1000)])
else:
    print('view-strategies NOT FOUND')
