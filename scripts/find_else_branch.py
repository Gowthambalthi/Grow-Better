with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    code = f.read()

pos = code.find('if(j)_.updateLiveCandle(I);else if(W){') + 800
print(code[pos:pos+1000])
