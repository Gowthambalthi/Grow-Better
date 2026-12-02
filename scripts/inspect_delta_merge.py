with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8', errors='ignore') as f:
    code = f.read()

idx = code.find('Applied historical deltas to')
if idx != -1:
    print(code[max(0, idx-400):min(len(code), idx+400)])
else:
    print("Not found")
