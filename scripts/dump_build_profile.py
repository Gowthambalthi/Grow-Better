with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    text = f.read()

pos = text.find('_buildProfile(')
if pos != -1:
    print("Found _buildProfile at", pos)
    print(text[pos:pos+2500])
else:
    print("Not found")
