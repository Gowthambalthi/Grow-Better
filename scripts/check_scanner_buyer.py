with open('public/custom-scanner.html', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('Buyer Delta (CVD)')
print(text[idx:idx+1200])
