import urllib.request
import json

def fetch(url):
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read().decode())
    except Exception as e:
        return {'error': str(e)}

# 1. Watchlist
wl = fetch('http://localhost:4000/api/watchlist')
items = wl.get('watchlist', [])
print(f'Watchlist total items: {len(items)}')
for sym in ['RELIANCE', 'SHRIRAMFIN', 'TCS', 'HDFCBANK']:
    stock = next((s for s in items if s.get('symbol') == sym), None)
    if stock:
        print(f"{sym}: LTP={stock.get('ltp')} (price={stock.get('price')}), Chg%={stock.get('changePercent')}%, Open={stock.get('open')}, High={stock.get('high')}, Low={stock.get('low')}, PrevClose={stock.get('prevClose')}")
    else:
        print(f"{sym}: Not found in watchlist")

# 2. Historical candles for RELIANCE
hc = fetch('http://localhost:4000/api/orderflow/historical-candles/RELIANCE')
candles = hc.get('candles', [])
print(f'RELIANCE historical candles count: {len(candles)}')
if candles:
    last_c = candles[-1]
    print(f"Latest candle: time={last_c.get('time')}, open={last_c.get('open')}, high={last_c.get('high')}, low={last_c.get('low')}, close={last_c.get('close')}, volume={last_c.get('volume')}, delta={last_c.get('delta')}")

# 3. Session profile for RELIANCE
sp = fetch('http://localhost:4000/api/orderflow/session-profile/RELIANCE')
print(f"RELIANCE session profile POC: {sp.get('poc')}, VAH: {sp.get('vah')}, VAL: {sp.get('val')}, Total Volume: {sp.get('totalVolume')}")

# 4. Big trades for RELIANCE
bt = fetch('http://localhost:4000/api/orderflow/history/big-trades/RELIANCE')
trades = bt.get('trades', [])
print(f'RELIANCE big trades count: {len(trades)}')
if trades:
    print('Sample big trade:', trades[0])

# 5. Custom scanner presets
presets = fetch('http://localhost:4000/custom-scanner')
ps = presets.get('scanners', [])
print(f'Custom scanner presets count: {len(ps)}')
for p in ps[:5]:
    print(f"  Preset: id={p.get('id')}, name={p.get('name')}")
