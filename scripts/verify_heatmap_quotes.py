import urllib.request
import json

url = 'http://localhost:4000/market/index-constituents?index=NIFTY%2050&period=d'
data = json.loads(urllib.request.urlopen(url).read())
print('Total stocks in NIFTY 50:', data.get('total'))
stocks = {s['symbol']: s for s in data.get('stocks', [])}
for sym in ['INDUSINDBK', 'AXISBANK', 'APOLLOHOSP', 'SBIN', 'KOTAKBANK', 'BAJFINANCE', 'RELIANCE', 'TCS']:
    s = stocks.get(sym, {})
    print(f"{sym:12} LTP: {str(s.get('lastPrice')):<8} chg%: {str(s.get('pChange')):<6} src: {str(s.get('source')):<10} broker: {str(s.get('broker'))}")

url_bank = 'http://localhost:4000/market/index-constituents?index=NIFTY%20BANK&period=d'
data_bank = json.loads(urllib.request.urlopen(url_bank).read())
print('Total stocks in NIFTY BANK:', data_bank.get('total'))
stocks_bank = {s['symbol']: s for s in data_bank.get('stocks', [])}
for sym in ['HDFCBANK', 'ICICIBANK', 'KOTAKBANK', 'AXISBANK', 'SBIN', 'INDUSINDBK', 'PNB']:
    s = stocks_bank.get(sym, {})
    print(f"{sym:12} LTP: {str(s.get('lastPrice')):<8} chg%: {str(s.get('pChange')):<6} src: {str(s.get('source')):<10} broker: {str(s.get('broker'))}")
