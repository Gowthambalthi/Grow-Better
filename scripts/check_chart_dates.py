import urllib.request
import json

for sym in ['NIFTY%2050', 'RELIANCE', 'TCS', 'HDFCBANK', 'INDUSINDBK']:
    url = f'http://localhost:4000/orderflow/historical-candles/{sym}?interval=daily'
    data = json.loads(urllib.request.urlopen(url).read())
    candles = data.get('candles', [])
    first_d = candles[0].get('date') if candles else None
    last_d = candles[-1].get('date') if candles else None
    print(f"{sym:15} count: {len(candles)} first: {first_d} last: {last_d}")
