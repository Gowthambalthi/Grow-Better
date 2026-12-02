import re

with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8', errors='ignore') as f:
    code = f.read()

# Look for fetch or get with template literals like `/chart-data/${...}` or similar
matches = re.findall(r'(\w+\.(?:get|post)\([`\'\"][^`\'\"]*(?:chart|candle|orderflow)[^`\'\"]*[`\'\"][^\)]*\))', code)
for m in matches:
    print("Match:", m[:150])

matches2 = re.findall(r'(`[^`]*(?:chart|candle|orderflow)[^`]*`)', code)
for m in matches2:
    print("Template:", m[:150])
