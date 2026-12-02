import re

for path in ['data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    urls = sorted(set(re.findall(r'["\'](/[a-zA-Z0-9_/${}-]*(?:orderflow|chart|footprint|delta|svp|frvp|heatmap|depth|imbalance|candles|market-eye)[a-zA-Z0-9_/${}-]*)["\']', c)))
    print(f"=== {path} ===")
    for u in urls:
        print(" ", u)

with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    c = f.read()
i = c.find('AI Mentor')
if i != -1:
    print("=== AI Mentor bar in useChartData ===")
    print(c[max(0, i-250):i+250])
