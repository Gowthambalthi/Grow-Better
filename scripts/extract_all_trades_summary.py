import json
import math

def wilson_ci(wins, total, z=1.96):
    if total == 0:
        return (0.0, 0.0)
    p = wins / total
    denom = 1 + (z**2) / total
    center = (p + (z**2) / (2 * total)) / denom
    spread = (z * math.sqrt((p * (1 - p) / total) + (z**2) / (4 * total**2))) / denom
    return (round(max(0, (center - spread) * 100), 2), round(min(100, (center + spread) * 100), 2))

with open('data/scanner_backtest_verified.json', 'r') as f:
    verified = json.load(f)

summary = []

for job_id, data in verified.items():
    cfg = data.get('config', {})
    name = cfg.get('name')
    scanner_id = cfg.get('scannerId')
    m = data.get('metrics', {})
    trades = data.get('trades', [])
    
    total_trades = len(trades)
    winning = [t for t in trades if (t.get('pnl') or 0) > 0]
    losing = [t for t in trades if (t.get('pnl') or 0) < 0]
    win_rate = round(len(winning) / total_trades * 100, 2) if total_trades else 0
    ci_low, ci_high = wilson_ci(len(winning), total_trades)
    
    sorted_by_pnl = sorted(trades, key=lambda t: t.get('pnl_percent') or 0, reverse=True)
    top_5_wins = sorted_by_pnl[:5]
    top_5_losses = sorted_by_pnl[-5:]
    
    summary.append({
        'job_id': job_id,
        'scanner_id': scanner_id,
        'name': name,
        'total_trades': total_trades,
        'wins': len(winning),
        'losses': len(losing),
        'win_rate': win_rate,
        'wilson_95_ci': [ci_low, ci_high],
        'profit_factor': m.get('profit_factor'),
        'total_pnl_pct': m.get('total_return_pct', m.get('net_pnl_pct')),
        'expectancy': m.get('expectancy'),
        'max_drawdown_pct': m.get('max_drawdown_pct'),
        'sharpe_ratio': m.get('sharpe_ratio', m.get('sharpe')),
        'avg_win_pct': m.get('avg_win_pct'),
        'avg_loss_pct': m.get('avg_loss_pct'),
        'avg_holding_days': m.get('avg_holding_days'),
        'top_5_wins': top_5_wins,
        'top_5_losses': top_5_losses,
        'all_trades': trades
    })

with open('data/extracted_all_backtests_summary.json', 'w') as f:
    # write summary without all_trades to keep it compact
    json.dump([{k: v for k, v in s.items() if k != 'all_trades'} for s in summary], f, indent=2)

print(f"Successfully processed {len(summary)} strategies.")
for s in summary:
    print(f"[{s['scanner_id']}] {s['name']}")
    print(f"   Trades: {s['total_trades']} | Win Rate: {s['win_rate']}% (95% CI: {s['wilson_95_ci'][0]}% - {s['wilson_95_ci'][1]}%)")
    print(f"   PF: {s['profit_factor']} | PnL: {s['total_pnl_pct']}% | Max DD: {s['max_drawdown_pct']}%")
    print(f"   Top Win: {s['top_5_wins'][0]['symbol']} (+{s['top_5_wins'][0]['pnl_percent']}%) | Top Loss: {s['top_5_losses'][-1]['symbol']} ({s['top_5_losses'][-1]['pnl_percent']}%)")
