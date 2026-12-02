with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    code = f.read()

pos = code.find('setData(e,t){')
if pos == -1:
    pos = code.find('setData(')
print("setData around", pos)
print(code[max(0, pos-100):min(len(code), pos+800)])
