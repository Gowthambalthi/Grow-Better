with open('public/js/scalping-app.js', 'r', encoding='utf-8') as f:
    lines = f.readlines()

for i, l in enumerate(lines):
    if 'function TopNewsSquareBox' in l:
        print(f"Line {i+1}")
        print(''.join(lines[i:i+150]))
        break
