import urllib.request, json

def test_endpoint(name, url):
    full_url = f"http://localhost:4000{url}"
    try:
        req = urllib.request.urlopen(full_url)
        data = json.loads(req.read().decode('utf-8'))
        print(f"\n[OK] {name}: {url}")
        if isinstance(data, dict):
            for k, v in list(data.items())[:6]:
                if isinstance(v, list):
                    print(f"   {k}: list with {len(v)} items")
                    if len(v) > 0 and isinstance(v[0], dict):
                        print(f"      sample item 0 keys: {list(v[0].keys())[:6]}")
                elif isinstance(v, dict):
                    print(f"   {k}: dict with keys {list(v.keys())[:6]}")
                else:
                    print(f"   {k}: {v}")
        elif isinstance(data, list):
            print(f"   list with {len(data)} items")
        return data
    except Exception as e:
        print(f"\n[ERROR] {name}: {url} -> {e}")
        return None

# Screener tab
test_endpoint("Top Movers (All)", "/api/market/top-movers?capFilter=all")
test_endpoint("Top Movers (Nifty 50)", "/api/market/top-movers?index=NIFTY%2050")
test_endpoint("Market Breadth", "/api/market/market-breadth")
test_endpoint("52-Week High", "/api/market/52-week-high?threshold=5")
test_endpoint("All-Time High", "/api/market/all-time-high?threshold=2")
test_endpoint("Market Indices", "/api/market/indices")

# Momentum Leaders tab
test_endpoint("Momentum Leaders (Large, daily)", "/api/market/momentum-leaders?limit=12&capFilter=large&timeframe=daily")
test_endpoint("Momentum Leaders (Mid, daily)", "/api/market/momentum-leaders?limit=12&capFilter=mid&timeframe=daily")
test_endpoint("Momentum Leaders (Small, daily)", "/api/market/momentum-leaders?limit=12&capFilter=small&timeframe=daily")
test_endpoint("Momentum Leaders (Large, weekly)", "/api/market/momentum-leaders?limit=12&capFilter=large&timeframe=weekly")
test_endpoint("Momentum Leaders (Large, monthly)", "/api/market/momentum-leaders?limit=12&capFilter=large&timeframe=monthly")

# Top Movers timeframe tab
test_endpoint("Top Movers Timeframe (Daily)", "/api/market/top-movers-timeframe?timeframe=daily&limit=25")
test_endpoint("Top Movers Timeframe (Weekly)", "/api/market/top-movers-timeframe?timeframe=weekly&limit=25")
test_endpoint("Top Movers Timeframe (Monthly)", "/api/market/top-movers-timeframe?timeframe=monthly&limit=25")

# Sector Rotation tab
test_endpoint("Sector Rotation", "/api/market/sector-rotation")
test_endpoint("Sector Leaders", "/api/market/sector-leaders")

# FII/DII tab
test_endpoint("FII/DII Trends", "/api/smart-money/fii-dii/trends")

# Global tab
test_endpoint("Global Markets", "/api/global-markets")

# Backtests tab
test_endpoint("Market Pulse Backtests Summary", "/api/backtests/market-pulse/summary")
test_endpoint("All Backtests Master", "/api/backtests/all")
