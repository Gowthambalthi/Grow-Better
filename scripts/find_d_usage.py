with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    code = f.read()

pos = 741778
chunk = code[pos:pos+15000]

import re
matches = [m.start() for m in re.finditer(r'setCandles|setData|dataStore', chunk)]
for p in matches:
    print("---")
    print(chunk[max(0, p-60):min(len(chunk), p+140)])
