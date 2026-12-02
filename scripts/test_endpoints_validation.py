import urllib.request, json

# 1. Historical Candles
req = urllib.request.urlopen('http://127.0.0.1:4000/api/orderflow/historical-candles/RELIANCE?interval=5minute&days=30')
d_c = json.loads(req.read().decode())
print('=== 1. Historical Candles ===')
print('Success:', d_c.get('success'), 'Count:', len(d_c.get('candles', [])))
print('syntheticBigTrades count:', len(d_c.get('syntheticBigTrades', [])))
if d_c.get('candles'):
    last_c = d_c['candles'][-1]
    print('Last candle close:', last_c.get('close'), 'volume:', last_c.get('volume'), 'poc:', last_c.get('poc'), 'delta:', last_c.get('delta'))
    print('priceRows in last candle:', len(last_c.get('priceRows', [])))

# 2. Deltas
req2 = urllib.request.urlopen('http://127.0.0.1:4000/api/orderflow/history/deltas/RELIANCE?from=0&to=0')
d_d = json.loads(req2.read().decode())
print('\n=== 2. Deltas ===')
print('Success:', d_d.get('success'), 'Deltas count:', len(d_d.get('deltas', [])))
if d_d.get('deltas'):
    last_d = d_d['deltas'][-1]
    print('Last delta:', last_d)

# 3. Big Trades
req3 = urllib.request.urlopen('http://127.0.0.1:4000/api/orderflow/history/big-trades/RELIANCE?from=0&to=0')
d_b = json.loads(req3.read().decode())
print('\n=== 3. Big Trades ===')
print('Success:', d_b.get('success'), 'Trades count:', len(d_b.get('trades', [])))
if d_b.get('trades'):
    print('Sample trades:')
    for t in d_b['trades'][:3]:
        print(' ', t)

# 4. Scanner test
body = json.dumps({'templateId': 'fresh_52w_high'}).encode()
req4 = urllib.request.Request('http://127.0.0.1:4000/api/custom-scanner/run', data=body, headers={'Content-Type': 'application/json'})
d_s = json.loads(urllib.request.urlopen(req4).read().decode())
print('\n=== 4. Fresh 52W High Scanner ===')
matches = [r['symbol'] for r in d_s.get('results', [])]
print('Matches count:', len(matches))
print('Top 5 matches:', matches[:5])
print('Is SHRIRAMFIN in matches?', 'SHRIRAMFIN' in matches)

# 5. Watchlist Ticker Quotes
body5 = json.dumps({'symbols': ['RELIANCE', 'SHRIRAMFIN', 'TCS']}).encode()
req5 = urllib.request.Request('http://127.0.0.1:4000/api/market/ticker-quotes', data=body5, headers={'Content-Type': 'application/json'})
d_q = json.loads(urllib.request.urlopen(req5).read().decode())
print('\n=== 5. Watchlist Ticker Quotes ===')
for q in d_q.get('quotes', []):
    print(' ', q['symbol'], 'LTP:', q['ltp'], 'change:', q['change'], 'pChange:', q['changePercent'], 'vol:', q['volume'])
