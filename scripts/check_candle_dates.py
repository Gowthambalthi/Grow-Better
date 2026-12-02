import urllib.request, json

req = urllib.request.urlopen('http://127.0.0.1:4000/api/orderflow/historical-candles/RELIANCE?interval=5minute&days=30')
data = json.loads(req.read().decode())
candles = data.get('candles', [])

dates = set(c['date'][:10] for c in candles)
print("Unique dates in candles:", sorted(dates))
print("Candles per date:")
from collections import Counter
counts = Counter(c['date'][:10] for c in candles)
for d, cnt in sorted(counts.items())[-5:]:
    print(f"  {d}: {cnt} candles, first: {candles[0]['date']}, last: {candles[-1]['date']}")
