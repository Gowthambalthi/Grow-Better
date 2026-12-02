with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('.on("zerodha-tick",le)')
print(text[idx-1200:idx-500])
