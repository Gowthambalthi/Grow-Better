with open('public/chart-viewer.html', 'r', encoding='utf-8') as f:
    text = f.read()

# Inspect around subchart
idx = text.find('// SUBCHART:')
print(text[idx:idx+1800])
