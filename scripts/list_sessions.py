import urllib.request, json

req = urllib.request.Request('http://localhost:4000/backtest')
with urllib.request.urlopen(req) as resp:
    data = json.loads(resp.read().decode())
sessions = data.get('sessions', [])
for s in sessions:
    print(f"[{s.get('id')}] {s.get('name')} | Trades: {s.get('total_trades')} | Win Rate: {s.get('win_rate')}% | PnL: {s.get('total_pnl_pct')}%")
