import urllib.request
import json

endpoints = [
    '/api/final/board',
    '/api/final/daily?days=6',
    '/api/strategy-showdown',
    '/api/terminal/swing',
    '/api/news/summary'
]

for ep in endpoints:
    try:
        with urllib.request.urlopen(f'http://localhost:4000{ep}', timeout=3) as resp:
            data = json.loads(resp.read().decode())
            print(f'=== {ep} === status: OK, type: {type(data).__name__}')
            if isinstance(data, dict):
                print('  keys:', list(data.keys())[:8])
                for k in ['calls', 'active', 'signals', 'items', 'rows', 'watchlist']:
                    if k in data and isinstance(data[k], list):
                        print(f'  {k} count:', len(data[k]))
                        if data[k] and isinstance(data[k][0], dict):
                            s = data[k][0]
                            print(f'  sample {k}[0]: sym={s.get("symbol")}, action={s.get("action")}, entry={s.get("entry") or s.get("price")}, ltp={s.get("ltp")}, target={s.get("target")}, sl={s.get("stopLoss") or s.get("sl")}')
    except Exception as e:
        print(f'=== {ep} === ERROR: {e}')
