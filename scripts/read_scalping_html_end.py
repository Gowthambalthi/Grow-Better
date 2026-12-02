with open('public/scalping.html', 'r', encoding='utf-8') as f:
    lines = f.readlines()
for i, l in enumerate(lines[-30:]):
    print(l, end='')
