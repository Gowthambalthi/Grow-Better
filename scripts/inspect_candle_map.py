with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8', errors='ignore') as f:
    code = f.read()

idx = code.find('Te.data.candles.map')
if idx != -1:
    print(code[max(0, idx-100):min(len(code), idx+600)])
else:
    print("Not found")
