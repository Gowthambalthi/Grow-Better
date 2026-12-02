import json
import numpy as np
import pandas as pd
from v2_rigorous_breakout_research import load_all_data

stock_data, nifty_data = load_all_data()

with open('data/breakout_mfe_mae_results.json') as f:
    trades = json.load(f)

immediate_failures = [t for t in trades if t['category'] == 'Immediate Failure']
print(f"Total Immediate Failures: {len(immediate_failures)}")

samples = []
for t in immediate_failures[:15]:
    sym = t['symbol']
    edate = t['entry_date']
    sig_date = t['sig_date']
    sd = stock_data[sym]
    mat, dates = sd['mat'], sd['dates']
    
    idx = dates.index(sig_date)
    # Candle on sig_date
    c_sig = mat[idx]
    c_ent = mat[idx+1]
    
    # 52w high
    lookback_252 = max(0, idx - 252)
    h_52w = np.max(mat[lookback_252:idx, 1])
    dist_52w = (h_52w - c_sig[3]) / c_sig[3] * 100
    
    # 20 EMA vs 50 EMA vs 200 EMA
    closes = mat[:, 3]
    ema20 = sd['ema20'][idx]
    ema200 = sd['ema200'][idx]
    
    # Range of prior 40 bars vs ATR
    base_window = mat[idx-40:idx]
    base_high = np.max(base_window[:, 1])
    base_low = np.min(base_window[:, 2])
    base_depth_pct = (base_high - base_low) / base_high * 100
    
    # Day 1 after entry performance
    day1_ret = (mat[idx+2, 3] - c_ent[0]) / c_ent[0] * 100 if idx + 2 < len(dates) else 0
    
    samples.append({
        'symbol': sym,
        'sig_date': sig_date,
        'entry_date': edate,
        'entry_p': t['entry_p'],
        'exit_date': t['exit_date'],
        'net_pnl': t['net_pnl'] * 100,
        'dist_52w': dist_52w,
        'base_depth_pct': base_depth_pct,
        'rvol': t['rvol'],
        'mfe_pct': t['mfe_pct'],
        'mae_pct': t['mae_pct']
    })

df_samples = pd.DataFrame(samples)
print(df_samples[['symbol', 'sig_date', 'entry_date', 'entry_p', 'dist_52w', 'base_depth_pct', 'rvol', 'net_pnl']])
