import urllib.request, json, time
time.sleep(1)

print('=== 1. Smart Money API ===')
r1 = urllib.request.urlopen('http://localhost:4000/api/order-blocks/board')
d1 = json.loads(r1.read())
board = d1.get('board', {})
stocks = board.get('stocks', [])
bulls = [s['sym'] for s in stocks if s['dir'] > 0][:5]
bears = [s['sym'] for s in stocks if s['dir'] < 0][:5]
print('Top 5 Bullish F&O:', bulls)
print('Top 5 Bearish F&O:', bears)

print('=== 2. Money Flow API ===')
r2 = urllib.request.urlopen('http://localhost:4000/api/money-flow/board')
d2 = json.loads(r2.read())
mf_board = d2.get('board', {})
print('Session YMD:', mf_board.get('sessionYmd'))
print('Total Market Turnover: Rs', mf_board.get('market', {}).get('v'), 'Cr')
print('Sectors count:', len(mf_board.get('sectors', [])))
for s in mf_board.get('sectors', [])[:4]:
    print(f"  {s['name']}: turnover=Rs {s['v']} Cr, return={s['p']}%, buyers={s['b']*100:.0f}%")

print('=== 3. Sector Map API ===')
r3 = urllib.request.urlopen('http://localhost:4000/api/sector-map/overview')
d3 = json.loads(r3.read())
ov = d3.get('overview', {})
print('Bench PX:', ov.get('bench', {}).get('px'))
print('Bench Month return:', ov.get('bench', {}).get('m'), '%')
print('Total Sectors:', len(ov.get('sectors', [])))
for s in ov.get('sectors', [])[:4]:
    print(f"  {s['name']}: today={s.get('t')}%, week={s.get('w')}%, month={s.get('m')}%")
