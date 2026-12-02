import requests

def test_endpoints():
    print("=== Testing Historical Candles ===")
    for sym in ['RELIANCE', 'NIFTY 50', 'TCS', 'HDFCBANK', 'INDUSINDBK']:
        url = f'http://localhost:4000/orderflow/historical-candles/{sym}?interval=day'
        try:
            r = requests.get(url).json()
            candles = r.get('candles', [])
            first_d = candles[0]['date'][:10] if candles else 'none'
            last_d = candles[-1]['date'][:10] if candles else 'none'
            print(f"{sym} (day): count={len(candles)}, first={first_d}, last={last_d}, source={r.get('source', 'fallback')}")
        except Exception as e:
            print(f"{sym} error: {e}")

    print("\n=== Testing Top Movers ===")
    try:
        r = requests.get('http://localhost:4000/market/top-movers').json()
        gainers = r.get('gainers', [])[:5]
        losers = r.get('losers', [])[:5]
        print("Top gainers:")
        for g in gainers:
            print(f"  {g.get('symbol')}: {g.get('changePercent')}% (₹{g.get('price')}), src={g.get('source')}")
        print("Top losers:")
        for l in losers:
            print(f"  {l.get('symbol')}: {l.get('changePercent')}% (₹{l.get('price')}), src={l.get('source')}")
    except Exception as e:
        print(f"Top movers error: {e}")

if __name__ == '__main__':
    test_endpoints()
