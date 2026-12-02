with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('nexus-ohlc-overlay')
print(text[idx-300:idx+400])
