with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    code = f.read()

pos = code.find('function _v(')
if pos == -1:
    pos = code.find('_v=')
print("Function _v around", pos)
print(code[max(0, pos-100):min(len(code), pos+1500)])
