import urllib.request
import json

def test(url):
    print(f"\n--- Testing: {url} ---")
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
            print("Status: OK, keys:", list(data.keys()))
            if "candles" in data:
                c = data["candles"]
                print(f"Candles count: {len(c)}")
                if len(c) > 0:
                    print("Sample last candle:", {k: c[-1].get(k) for k in ['date', 'time', 'open', 'close', 'volume', 'delta', 'cvd']})
            if "deltas" in data:
                d = data["deltas"]
                print(f"Deltas count: {len(d)}")
                if len(d) > 0:
                    print("Sample last delta:", d[-1])
    except Exception as e:
        print("Error:", e)

test("http://localhost:4000/api/orderflow/historical-candles/RELIANCE?interval=day")
test("http://localhost:4000/api/orderflow/historical-candles/RELIANCE?interval=5m")
test("http://localhost:4000/api/orderflow/historical-candles/RELIANCE?interval=15minute")
test("http://localhost:4000/api/orderflow/history/deltas/RELIANCE?interval=300000")
test("http://localhost:4000/api/chart/RELIANCE?tf=day")
test("http://localhost:4000/api/chart/RELIANCE?tf=5m")
