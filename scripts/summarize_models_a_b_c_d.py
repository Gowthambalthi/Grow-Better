import json
import pandas as pd
import numpy as np

with open('data/model_comparison_a_b_c_d.json') as f:
    data = json.load(f)

print("="*100)
print("             HEAD-TO-HEAD AUDIT: MODEL A vs MODEL B vs MODEL C vs MODEL D             ")
print("="*100)

metrics = [
    ('Trades', lambda m: f"{m['all']['total']}"),
    ('Win Rate (%)', lambda m: f"{m['all']['win_rate']:.2f}% [{m['all']['wilson_ci'][0]:.1f}%, {m['all']['wilson_ci'][1]:.1f}%]"),
    ('Profit Factor (PF)', lambda m: f"{m['all']['pf']:.2f}"),
    ('Expectancy E(R)', lambda m: f"{m['all']['mean_r']:+.3f}R [{m['all']['r_ci'][0]:+.2f}R, {m['all']['r_ci'][1]:+.2f}R]"),
    ('Avg Win (%)', lambda m: f"{m['all']['avg_win']:+.2f}%"),
    ('Avg Loss (%)', lambda m: f"{m['all']['avg_loss']:+.2f}%"),
    ('Max Drawdown (%)', lambda m: f"{m['all']['mdd']:.2f}%"),
    ('Cumulative Return (%)', lambda m: f"{m['all']['cum_ret']:+.2f}%"),
    ('--- IN-SAMPLE (Train) ---', lambda m: ""),
    ('Train Win Rate (%)', lambda m: f"{m['train']['win_rate']:.2f}%"),
    ('Train PF', lambda m: f"{m['train']['pf']:.2f}"),
    ('Train Expectancy E(R)', lambda m: f"{m['train']['mean_r']:+.3f}R"),
    ('--- OUT-OF-SAMPLE (Holdout) ---', lambda m: ""),
    ('OOS Trades', lambda m: f"{m['oos']['total']}"),
    ('OOS Win Rate (%)', lambda m: f"{m['oos']['win_rate']:.2f}% [{m['oos']['wilson_ci'][0]:.1f}%, {m['oos']['wilson_ci'][1]:.1f}%]"),
    ('OOS PF', lambda m: f"{m['oos']['pf']:.2f}"),
    ('OOS Expectancy E(R)', lambda m: f"{m['oos']['mean_r']:+.3f}R [{m['oos']['r_ci'][0]:+.2f}R, {m['oos']['r_ci'][1]:+.2f}R]"),
    ('OOS Avg Win (%)', lambda m: f"{m['oos']['avg_win']:+.2f}%"),
    ('OOS Avg Loss (%)', lambda m: f"{m['oos']['avg_loss']:+.2f}%")
]

print(f"{'Metric':<32} | {'Model A (Original)':<20} | {'Model B (+1R BE)':<20} | {'Model C (-0.65R Cut)':<20} | {'Model D (Both)':<20}")
print("-" * 125)

for name, fn in metrics:
    if name.startswith('---'):
        print(f"{name:<32} | {'':<20} | {'':<20} | {'':<20} | {'':<20}")
    else:
        val_a = fn(data['A'])
        val_b = fn(data['B'])
        val_c = fn(data['C'])
        val_d = fn(data['D'])
        print(f"{name:<32} | {val_a:<20} | {val_b:<20} | {val_c:<20} | {val_d:<20}")

print("-" * 125)

# Detailed Look at 2026 Calls across Models
print("\n" + "="*100)
print("             2026 OUT-OF-SAMPLE TRADES ACROSS THE 4 MODELS             ")
print("="*100)

trades_a = {t['symbol'] + '_' + t['entry_date']: t for t in data['A']['trades'] if t['entry_date'] >= '2026-01-01'}
trades_b = {t['symbol'] + '_' + t['entry_date']: t for t in data['B']['trades'] if t['entry_date'] >= '2026-01-01'}
trades_c = {t['symbol'] + '_' + t['entry_date']: t for t in data['C']['trades'] if t['entry_date'] >= '2026-01-01'}
trades_d = {t['symbol'] + '_' + t['entry_date']: t for t in data['D']['trades'] if t['entry_date'] >= '2026-01-01'}

all_keys = sorted(trades_a.keys(), key=lambda k: trades_a[k]['entry_date'])

print(f"{'Stock':<11} | {'Entry Date':<10} | {'Model A PnL (R)':<18} | {'Model B PnL (R)':<18} | {'Model C PnL (R)':<18} | {'Model D PnL (R)':<18}")
print("-" * 105)

for k in all_keys:
    ta = trades_a[k]
    tb = trades_b[k]
    tc = trades_c[k]
    td = trades_d[k]
    sym = ta['symbol']
    edate = ta['entry_date']
    
    sa = f"{ta['net_pnl']*100:>+5.2f}% ({ta['r_mult']:>+4.2f}R)"
    sb = f"{tb['net_pnl']*100:>+5.2f}% ({tb['r_mult']:>+4.2f}R)"
    sc = f"{tc['net_pnl']*100:>+5.2f}% ({tc['r_mult']:>+4.2f}R)"
    sd = f"{td['net_pnl']*100:>+5.2f}% ({td['r_mult']:>+4.2f}R)"
    
    print(f"{sym:<11} | {edate:<10} | {sa:<18} | {sb:<18} | {sc:<18} | {sd:<18}")

print("-" * 105)
