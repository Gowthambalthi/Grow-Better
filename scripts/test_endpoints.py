import urllib.request
import json

endpoints = [
    ('GET', 'http://localhost:4000/api/portfolio/holdings'),
    ('GET', 'http://localhost:4000/api/portfolio/positions'),
    ('GET', 'http://localhost:4000/api/portfolio/margins'),
    ('GET', 'http://localhost:4000/api/funds'),
    ('GET', 'http://localhost:4000/api/watchlist/highlights'),
    ('GET', 'http://localhost:4000/market/top-movers'),
    ('GET', 'http://localhost:4000/api/dashboard-layouts/fno'),
    ('GET', 'http://localhost:4000/desks/mover-candles?symbols=INDUSINDBK,EIHOTEL'),
]

for method, url in endpoints:
    req = urllib.request.Request(url, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = resp.read()
            parsed = json.loads(data) if b'{' in data else 'non-json'
            if 'top-movers' in url:
                g = [x['symbol'] + ' (' + str(x.get('percentChange', x.get('changePercent'))) + '%)' for x in parsed.get('gainers', [])[:5]]
                print(f'{url}: 200 OK, Gainers: {g}')
            elif 'highlights' in url:
                print(f'{url}: 200 OK, Highlights count: {len(parsed)}')
            else:
                summary = str(parsed)[:80]
                print(f'{url}: 200 OK -> {summary}')
    except Exception as e:
        print(f'{url}: ERROR {e}')

# Also test PUT on dashboard-layouts
try:
    put_req = urllib.request.Request('http://localhost:4000/api/dashboard-layouts/fno', data=b'{"test": 123}', headers={'Content-Type': 'application/json'}, method='PUT')
    with urllib.request.urlopen(put_req, timeout=5) as resp:
        print(f'PUT /api/dashboard-layouts/fno: {resp.status} {resp.read().decode()}')
except Exception as e:
    print(f'PUT /api/dashboard-layouts/fno: ERROR {e}')
