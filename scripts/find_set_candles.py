with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    code = f.read()

pos = code.find('this._dataSetSeq=(this._dataSetSeq||0)+1,this.dataStore.setCandles(e)')
print(code[pos:pos+500])
