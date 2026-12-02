import urllib.request
import json

endpoints = [
    "/api/market/52-week-high?threshold=5",
    "/api/market/all-time-high?threshold=2",
    "/api/market/indices",
    "/api/market/market-breadth",
    "/api/market/sector-leaders?index=NIFTY%20AUTO",
    "/api/market/sector-rotation",
    "/api/market/index-constituents?index=NIFTY%2050",
    "/api/market/momentum-leaders?limit=12&capFilter=large&timeframe=daily",
    "/api/market/top-movers",
    "/api/market/top-movers-timeframe?timeframe=daily&limit=25",
    "/api/smart-money/fii-dii/oi?days=30",
    "/api/smart-money/fii-dii/pressure?days=30",
    "/api/smart-money/fii-dii/trends?days=30"
]

print("=== Testing All 13 Market Pulse Endpoints on Live Server ===")
for ep in endpoints:
    url = "http://localhost:4000" + ep
    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=5) as res:
            status = res.getcode()
            data = json.loads(res.read().decode('utf-8'))
            keys = list(data.keys()) if isinstance(data, dict) else f"list({len(data)})"
            print(f"PASS {status} {ep} -> {keys}")
    except Exception as e:
        print(f"FAIL {ep} -> {e}")
