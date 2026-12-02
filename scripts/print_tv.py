with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    content = f.read()

pos = 911491
end_pos = content.find('export{', pos)
print("Tv length:", end_pos - pos)
print(content[pos:pos+4000])
