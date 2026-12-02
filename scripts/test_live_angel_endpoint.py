import requests
import json

r = requests.get('http://127.0.0.1:4000/api/market/top-movers?index=NIFTY%2050')
data = r.json()
print('Status:', r.status_code)
print('Source:', data.get('source'))
print('Broker:', data.get('broker'))
print('Total Gainers:', len(data.get('gainers', [])))
print('Total Losers:', len(data.get('losers', [])))

print('\nTOP 5 ANGEL ONE GAINERS (NIFTY 50):')
for g in data.get('gainers', [])[:5]:
    sym = g['symbol']
    px = g['price']
    chg = g['change']
    pct = g['changePercent']
    vol = g['volume']
    src = g.get('source')
    print(f"  {sym:12s} Price: {px:8.2f}  Change: {chg:+6.2f} ({pct:+.2f}%)  Vol: {vol:,}  Source: {src}")

print('\nTOP 5 ANGEL ONE LOSERS (NIFTY 50):')
for l in data.get('losers', [])[:5]:
    sym = l['symbol']
    px = l['price']
    chg = l['change']
    pct = l['changePercent']
    vol = l['volume']
    src = l.get('source')
    print(f"  {sym:12s} Price: {px:8.2f}  Change: {chg:+6.2f} ({pct:+.2f}%)  Vol: {vol:,}  Source: {src}")
