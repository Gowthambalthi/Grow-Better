txt = open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8').read()
idx = txt.find('useChartSidePanel')
print(txt[idx-50:idx+300])
