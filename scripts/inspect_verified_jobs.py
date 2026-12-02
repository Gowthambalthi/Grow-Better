import json

with open('data/scanner_backtest_verified.json', 'r') as f:
    verified = json.load(f)

print(f"Total verified backtest jobs: {len(verified)}\n")
for job_id, data in verified.items():
    cfg = data.get('config', {})
    scanner_id = cfg.get('scannerId')
    name = cfg.get('name')
    metrics = data.get('metrics', {})
    trades = data.get('trades', [])
    print(f"JobID: {job_id}")
    print(f"  Scanner ID: {scanner_id}")
    print(f"  Name: {name}")
    print(f"  Total Trades: {len(trades)}")
    print(f"  Win Rate: {metrics.get('win_rate')}% | Profit Factor: {metrics.get('profit_factor')} | Net PnL: {metrics.get('total_return_pct', metrics.get('net_pnl_pct'))}%")
    print(f"  Avg Win: {metrics.get('avg_win_pct')}% | Avg Loss: {metrics.get('avg_loss_pct')}% | Max DD: {metrics.get('max_drawdown_pct')}%")
    if trades:
        print(f"  Sample Trade 1: {trades[0]}")
        print(f"  Sample Trade Last: {trades[-1]}")
    print("-" * 60)
