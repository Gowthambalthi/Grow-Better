with open('public/chart-viewer.html', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('// SUBCHART: Cumulative Volume Delta (CVD)')
print(text[idx:idx+1500])
