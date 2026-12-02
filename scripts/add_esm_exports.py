with open("data/volumelens_dump/assets/lightweight-charts.production-DQ489WXI.js", "a", encoding="utf-8") as f:
    f.write("\nconst LC = (typeof window !== 'undefined' ? window.LightweightCharts : null) || {};\nexport const q = LC.createChart;\nexport const R = LC.CandlestickSeries;\nexport const V = LC.HistogramSeries;\nexport default LC;\n")
print("Appended ESM exports to lightweight-charts.production-DQ489WXI.js")
