with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    text = f.read()

idx = 880063
print(text[idx-400:idx+200])
