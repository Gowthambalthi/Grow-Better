with open('common/market/volumeLensEngine.js', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('getStockDetail(symbol, liveQuotes')
print(text[idx+700:idx+1800])
