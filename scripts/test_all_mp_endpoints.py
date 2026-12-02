import urllib.request, json

endpoints = [
    '/api/market/market-breadth',
    '/api/market/top-movers',
    '/api/market/top-movers?capFilter=large',
    '/api/market/top-movers?capFilter=mid',
    '/api/market/top-movers?capFilter=small',
    '/api/market/top-movers?index=NIFTY%2050',
    '/api/market/top-movers?marketFilter=fno',
    '/api/market/sector-leaders',
    '/api/market/52-week-high?threshold=5',
    '/api/market/all-time-high?threshold=2',
    '/api/market/indices',
    '/api/market/sector-rotation',
    '/api/market/index-constituents?index=NIFTY%2050&period=d',
    '/api/market/momentum-leaders?limit=12&capFilter=large&timeframe=daily',
    '/api/market/momentum-leaders?limit=12&capFilter=mid&timeframe=daily',
    '/api/market/momentum-leaders?limit=12&capFilter=small&timeframe=daily',
    '/api/market/top-movers-timeframe?timeframe=daily&limit=25',
    '/api/market/top-movers-timeframe?timeframe=weekly&limit=25',
    '/api/market/top-movers-timeframe?timeframe=monthly&limit=25',
    '/api/smart-money/fii-dii/trends?days=30',
    '/api/smart-money/fii-dii/pressure?days=10',
    '/api/smart-money/fii-dii/oi?days=30',
    '/api/global-markets',
    '/api/backtests/market-pulse',
    '/api/sector-map/overview',
    '/api/sector-map/today',
    '/api/sector-map/sector/AUTO',
    '/api/sector-map/stock/RELIANCE'
]

print(f"Testing {len(endpoints)} endpoints...", flush=True)
for ep in endpoints:
    url = f"http://localhost:4000{ep}"
    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            keys = list(data.keys())
            count_info = ""
            for k in ['movers', 'stocks', 'leaders', 'gainers', 'losers', 'data', 'sectors', 'breadth']:
                if k in data:
                    v = data[k]
                    if isinstance(v, list):
                        count_info += f" | {k}: {len(v)}"
                    elif isinstance(v, dict):
                        count_info += f" | {k}: dict({len(v)})"
            print(f"OK {resp.status}: {ep} -> keys: {keys[:4]}{count_info}", flush=True)
    except Exception as e:
        print(f"FAIL: {ep} -> {e}", flush=True)
