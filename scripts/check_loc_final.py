with open('public/final.html', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('showdownTbody')
while idx != -1:
    print('Found at:', idx)
    print(text[max(0, idx-100):min(len(text), idx+100)])
    idx = text.find('showdownTbody', idx+1)
