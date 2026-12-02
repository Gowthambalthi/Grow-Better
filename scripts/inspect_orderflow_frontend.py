with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    c = f.read()

idx = 352345
print('=== Line 352345 context ===')
print(c[idx-200:idx+300])
