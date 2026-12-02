with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    code = f.read()

pos = code.find('function L1(')
if pos == -1:
    pos = code.find('L1=')
print("Function L1 around", pos)
print(code[max(0, pos-100):min(len(code), pos+1500)])
