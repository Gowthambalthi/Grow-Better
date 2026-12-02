with open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8') as f:
    c = f.read()

t1 = 'change:a.current_price!=null&&a.ohlc?.close!=null?a.current_price-a.ohlc.close:null'
t2 = 'children:i.change!=null?(i.change>=0?"+":"")+Number(i.change).toFixed(2):"—"'

print('t1 in c:', t1 in c)
print('t2 in c:', t2 in c)
