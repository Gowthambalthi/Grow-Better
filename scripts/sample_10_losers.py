import json

with open("data/unified_backtest_trades.json") as f:
    trades = json.load(f)

losses = [t for t in trades if not t['win']]

print(f"{'Pattern':22} | {'Symbol':12} | {'Entry Date':12} | {'Exit Date':12} | {'PnL':8} | {'Exit Reason'}")
print("=" * 80)

# 1. Cup & Handle losers (top 3)
ch_losses = [t for t in losses if t['pattern'] == 'CUP_AND_HANDLE']
ch_losses.sort(key=lambda x: x['pnl_pct'])
for t in ch_losses[:4]:
    print(f"{t['pattern']:22} | {t['sym']:12} | {t['entry_date']:12} | {t['exit_date']:12} | {t['pnl_pct']:6.2f}% | {t['exit_reason']}")

# 2. Ascending Triangle losers (all 3)
asc_losses = [t for t in losses if t['pattern'] == 'ASCENDING_TRIANGLE']
asc_losses.sort(key=lambda x: x['pnl_pct'])
for t in asc_losses:
    print(f"{t['pattern']:22} | {t['sym']:12} | {t['entry_date']:12} | {t['exit_date']:12} | {t['pnl_pct']:6.2f}% | {t['exit_reason']}")

# 3. Symmetrical Triangle losers (top 2)
sym_losses = [t for t in losses if t['pattern'] == 'SYMMETRICAL_TRIANGLE']
sym_losses.sort(key=lambda x: x['pnl_pct'])
for t in sym_losses[:2]:
    print(f"{t['pattern']:22} | {t['sym']:12} | {t['entry_date']:12} | {t['exit_date']:12} | {t['pnl_pct']:6.2f}% | {t['exit_reason']}")

# 4. Multi-month base losers (top 3)
mb_losses = [t for t in losses if t['pattern'] == 'MULTI_MONTH_BASE']
mb_losses.sort(key=lambda x: x['pnl_pct'])
for t in mb_losses[:3]:
    print(f"{t['pattern']:22} | {t['sym']:12} | {t['entry_date']:12} | {t['exit_date']:12} | {t['pnl_pct']:6.2f}% | {t['exit_reason']}")
