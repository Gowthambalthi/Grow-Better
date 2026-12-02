with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    c = f.read()

t1 = 'return{...Le,delta:Te,bucketVolume:Ye}'
t2 = 'Te.data.source==="yahoo_realtime"?(se(te,Ue),Te.data.syntheticBigTrades?.length>0&&o(Te.data.syntheticBigTrades)):Ye?Te.data.syntheticBigTrades&&o(Te.data.syntheticBigTrades):Te.data.source!=="yahoo"&&Te.data.source!=="cache"&&se(te,Ue)'
t3 = 'const te=!!localStorage.getItem("token");$1({symbol:d,dataSource:u,hasToken:te})&&Ie(d)'
t4 = 't&&this.viewport.setTimeframeZoom(t),this._realignMTFIndicators(),this._dirtyAll()}'

print('t1 in c:', t1 in c)
print('t2 in c:', t2 in c)
print('t3 in c:', t3 in c)
print('t4 in c:', t4 in c)
