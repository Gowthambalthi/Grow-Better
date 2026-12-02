import json

with open('data/scanner_backtest_presets.json', 'r') as f:
    d = json.load(f)

for r in d.get('results', []):
    m = r.get('metrics', {})
    print(f"[{r.get('id')}] {r.get('name')} -> jobId: {r.get('jobId')}, trades: {m.get('total_trades')}, WR: {m.get('win_rate')}%, PnL: {m.get('total_return_pct')}%")
