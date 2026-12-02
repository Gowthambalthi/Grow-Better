import json

with open("data/unified_backtest_trades.json") as f:
    trades = json.load(f)

ch_losses = [t for t in trades if t['pattern'] == 'CUP_AND_HANDLE' and not t['win']]
ch_losses.sort(key=lambda x: x['pnl_pct'])

for i, t in enumerate(ch_losses[:10], 1):
    print(f"#{i}: {t['sym']} | Entry: {t['entry_date']} @ {t['entry_price']} | Stop: {t['stop_price']}")
