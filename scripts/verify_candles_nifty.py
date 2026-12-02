import urllib.request
import json
import time

time.sleep(1)

tests = [
    ("Context NIFTY 50", "http://localhost:4000/api/watchlist/alerts/context/NIFTY%2050"),
    ("Daily 5Y NIFTY 50", "http://localhost:4000/api/orderflow/historical-candles/NIFTY%2050?interval=day&days=1825"),
    ("Weekly 5Y NIFTY 50", "http://localhost:4000/api/orderflow/historical-candles/NIFTY%2050?interval=week&days=1825"),
    ("Monthly 5Y NIFTY 50", "http://localhost:4000/api/orderflow/historical-candles/NIFTY%2050?interval=month&days=1825"),
    ("15m 30D NIFTY 50", "http://localhost:4000/api/orderflow/historical-candles/NIFTY%2050?interval=15minute&days=30"),
    ("5m 15D NIFTY 50", "http://localhost:4000/api/orderflow/historical-candles/NIFTY%2050?interval=5minute&days=15"),
    ("1m 5D NIFTY 50", "http://localhost:4000/api/orderflow/historical-candles/NIFTY%2050?interval=1minute&days=5"),
    ("Daily INFY", "http://localhost:4000/api/orderflow/historical-candles/INFY?interval=day&days=365"),
    ("Daily RELIANCE", "http://localhost:4000/api/orderflow/historical-candles/RELIANCE?interval=day&days=365"),
    ("Indices NIFTY 50", "http://localhost:4000/market/indices"),
]

for name, url in tests:
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            data = json.loads(resp.read())
            if "candles" in data:
                c = data["candles"]
                first_d = c[0]["date"][:10] if c else "none"
                last_d = c[-1]["date"][:10] if c else "none"
                last_c = c[-1]["close"] if c else 0
                print(f"[OK] {name}: count={len(c)}, range=[{first_d} to {last_d}], last_close={last_c}")
            elif "symbol" in data:
                print(f"[OK] {name}: price={data.get('price')}, prevClose={data.get('prevClose')}, change={data.get('change')} ({data.get('changePercent')}%)")
            elif "indices" in data:
                n = next((x for x in data["indices"] if x.get("symbol") == "NIFTY 50"), None)
                if n:
                    print(f"[OK] {name}: lastPrice={n.get('lastPrice')}, prevClose={n.get('prevClose')}, change={n.get('change')} ({n.get('changePercent')}%)")
            else:
                print(f"[OK] {name}: {str(data)[:100]}")
    except Exception as e:
        print(f"[FAIL] {name}: {e}")
