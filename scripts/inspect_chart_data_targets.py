with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    c = f.read()

idx = c.find('syntheticBigTrades')
print('=== syntheticBigTrades check ===')
print(repr(c[idx-50:idx+250]))

idx_token = c.find('hasToken:te})&&Ie(d)')
print('=== hasToken check ===')
print(repr(c[idx_token-40:idx_token+50]))
