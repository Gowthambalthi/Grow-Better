import urllib.request
import json
import time

time.sleep(1)

def test_url(url, desc):
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json'})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode())
            print(f'✅ {desc} ({url}) -> HTTP 200 OK')
            if isinstance(data, dict):
                print('   Keys:', list(data.keys())[:8])
                if 'quote' in data:
                    q = data['quote']
                    print(f"   Quote: LTP={q.get('ltp')}, Chg={q.get('change')}, Chg%={q.get('changePct')}%, Open={q.get('open')}, High={q.get('high')}, Low={q.get('low')}")
                    print(f"   Delta: Bar Delta={q.get('delta')}, Session CVD={q.get('cvd')}, Buyer%={q.get('buyerPct')}%")
                if 'aiPrediction' in data:
                    ai = data['aiPrediction']
                    print(f"   AI Prediction: {ai.get('direction')} ({ai.get('probability')}%) -> Target: ₹{ai.get('target')}, SL: ₹{ai.get('stopLoss')}")
                if 'candles' in data:
                    print(f"   Candles count: {len(data['candles'])}")
                if 'bigTrades' in data:
                    print(f"   Big trades count: {len(data['bigTrades'])}")
                if 'keyLevels' in data:
                    print(f"   Key levels: {data['keyLevels']}")
            return True
    except Exception as e:
        print(f'❌ {desc} ({url}) -> ERROR: {e}')
        return False

# 1. Test chart endpoint for RELIANCE
test_url('http://localhost:4000/api/chart/RELIANCE?tf=5m', 'RELIANCE 5m Chart API')

# 2. Test chart endpoint for SHRIRAMFIN
test_url('http://localhost:4000/api/chart/SHRIRAMFIN?tf=5m', 'SHRIRAMFIN 5m Chart API')

# 3. Test watchlist
test_url('http://localhost:4000/api/watchlist', 'Enriched Watchlist API')

# 4. Test proxied /api/final/board from Node server
test_url('http://localhost:4000/api/final/board', 'Proxied Strategy Board API')

# 5. Test proxied /api/strategy-showdown
test_url('http://localhost:4000/api/strategy-showdown', 'Proxied Strategy Showdown API')
