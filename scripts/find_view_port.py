with open('public/board.html', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('id="view-portfolio"')
print(text[max(0, idx-600):idx+200])
