import requests
import json

BASE = "http://localhost:4000"

endpoints = [
    "/api/market/indices",
    "/api/market/market-status",
    "/api/market/market-breadth",
    "/api/market/sector-rotation",
    "/api/watchlist/highlights?limit=6",
    "/api/fno/cc/dashboard?underlying=NIFTY",
    "/api/desks/fno-feed?underlying=NIFTY",
    "/api/pyramid-trades/active?limit=3",
    "/api/broker/settings/status",
    "/api/broker/status",
    "/api/portfolio/summary",
    "/api/portfolio/holdings",
    "/api/portfolio/positions",
    "/api/funds",
    "/api/desks",
    "/api/dashboard-layouts"
]

print("=== Auditing Dashboard Backend Endpoints ===")
for ep in endpoints:
    url = f"{BASE}{ep}"
    try:
        r = requests.get(url, timeout=5)
        data = r.json()
        print(f"\nEndpoint: {ep} (Status: {r.status_code})")
        # Print summary of response
        if isinstance(data, dict):
            keys = list(data.keys())[:8]
            print(f"  Keys: {keys}")
            if "source" in data:
                print(f"  Source: {data.get('source')}, Broker: {data.get('broker')}")
            if "indices" in data:
                for idx in data["indices"][:3]:
                    print(f"  Index: {idx.get('name') or idx.get('symbol')} -> Price: {idx.get('price') or idx.get('lastPrice')}, Source: {idx.get('source')}")
            if "stocks" in data:
                print(f"  Stocks count: {len(data['stocks'])}")
            if "holdings" in data:
                print(f"  Holdings count: {len(data['holdings'])}")
            if "positions" in data:
                print(f"  Positions count: {len(data['positions'])}")
            if "summary" in data:
                print(f"  Summary: {data['summary']}")
        elif isinstance(data, list):
            print(f"  List count: {len(data)}, first item: {data[0] if data else None}")
    except Exception as e:
        print(f"Endpoint: {ep} -> Error: {e}")
