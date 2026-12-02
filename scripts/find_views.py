with open('public/board.html', 'r', encoding='utf-8') as f:
    text = f.read()

for i, line in enumerate(text.split('\n')[:1500]):
    if 'id="view-' in line or 'class="page' in line or 'id="strategies' in line or 'id="board' in line or 'id="main' in line:
        print(f'{i+1}: {line.strip()[:100]}')
