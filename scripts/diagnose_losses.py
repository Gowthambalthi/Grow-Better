import json
import numpy as np
import pandas as pd
from v2_rigorous_breakout_research import load_all_data

stock_data, nifty_data = load_all_data()

with open('data/model_comparison_a_b_c_d.json') as f:
    d = json.load(f)

trades = d['A']['trades']
losses = [t for t in trades if not t['win']]
wins = [t for t in trades if t['win']]

print(f"Total Trades: {len(trades)}")
print(f"Wins: {len(wins)} ({len(wins)/len(trades)*100:.1f}%)")
print(f"Losses: {len(losses)} ({len(losses)/len(trades)*100:.1f}%)")

# Detailed diagnosis of every loss
loss_analysis = []

for t in losses:
    sym = t['symbol']
    edate = t['entry_date']
    if sym not in stock_data: continue
    
    sd = stock_data[sym]
    mat, dates, ema20, ema200 = sd['mat'], sd['dates'], sd['ema20'], sd['ema200']
    
    if edate not in dates: continue
    idx = dates.index(edate)
    entry_p = t['entry_p']
    
    # 1. Distance from 52-Week High (252 trading days)
    lookback_252 = max(0, idx - 252)
    high_52w = np.max(mat[lookback_252:idx, 1])
    dist_from_52w = (high_52w - entry_p) / entry_p * 100
    
    # 2. 50 EMA
    closes = mat[:, 3]
    alpha50 = 2.0 / 51
    ema50 = np.zeros(len(closes))
    ema50[0] = closes[0]
    for k in range(1, len(closes)):
        ema50[k] = alpha50 * closes[k] + (1 - alpha50) * ema50[k-1]
        
    ribbon_aligned = (ema20[idx] > ema50[idx]) and (ema50[idx] > ema200[idx])
    
    # 3. 3-Month Momentum / Return of the stock (60 bars)
    ret_60d = (entry_p - closes[idx-60]) / closes[idx-60] * 100 if idx >= 60 else 0
    
    # 4. What was NIFTY doing over the trade holding period?
    exit_date = t['exit_date']
    nifty_return_during_trade = 0.0
    if nifty_data and edate in nifty_data and exit_date in nifty_data:
        nifty_entry = nifty_data[edate][0]
        nifty_exit = nifty_data[exit_date][0]
        nifty_return_during_trade = (nifty_exit - nifty_entry) / nifty_entry * 100
        
    loss_analysis.append({
        'symbol': sym,
        'entry_date': edate,
        'entry_p': entry_p,
        'exit_date': exit_date,
        'net_pnl_pct': t['net_pnl'] * 100,
        'r_mult': t['r_mult'],
        'dist_from_52w_pct': dist_from_52w,
        'ribbon_aligned': ribbon_aligned,
        'stock_60d_ret_pct': ret_60d,
        'nifty_pnl_pct': nifty_return_during_trade,
        'is_oos': t['is_oos']
    })

df_loss = pd.DataFrame(loss_analysis)

print("\n" + "="*80)
print("                    DIAGNOSIS OF THE 62 LOSING TRADES                    ")
print("="*80)

print(f"1. DISTANCE FROM 52-WEEK HIGH:")
print(f"   Avg distance from 52-week high in Losses: {df_loss['dist_from_52w_pct'].mean():.2f}%")
print(f"   Losses where stock was > 15% BELOW 52-week high: {(df_loss['dist_from_52w_pct'] > 15).sum()} / {len(df_loss)} ({(df_loss['dist_from_52w_pct'] > 15).mean()*100:.1f}%)")

print(f"\n2. EMA RIBBON ALIGNMENT (Stage 2 Uptrend: 20 > 50 > 200 EMA):")
print(f"   Losses where 20 > 50 > 200 EMA was FALSE: {(~df_loss['ribbon_aligned']).sum()} / {len(df_loss)} ({(~df_loss['ribbon_aligned']).mean()*100:.1f}%)")

print(f"\n3. NIFTY MARKET ENVIRONMENT DURING TRADE:")
print(f"   Avg NIFTY return while in trade: {df_loss['nifty_pnl_pct'].mean():.2f}%")
print(f"   Losses where NIFTY fell during the trade: {(df_loss['nifty_pnl_pct'] < 0).sum()} / {len(df_loss)} ({(df_loss['nifty_pnl_pct'] < 0).mean()*100:.1f}%)")

# Now check the same metrics for WINS!
win_analysis = []
for t in wins:
    sym = t['symbol']
    edate = t['entry_date']
    if sym not in stock_data: continue
    sd = stock_data[sym]
    mat, dates, ema20, ema200 = sd['mat'], sd['dates'], sd['ema20'], sd['ema200']
    if edate not in dates: continue
    idx = dates.index(edate)
    entry_p = t['entry_p']
    
    lookback_252 = max(0, idx - 252)
    high_52w = np.max(mat[lookback_252:idx, 1])
    dist_from_52w = (high_52w - entry_p) / entry_p * 100
    
    closes = mat[:, 3]
    alpha50 = 2.0 / 51
    ema50 = np.zeros(len(closes))
    ema50[0] = closes[0]
    for k in range(1, len(closes)):
        ema50[k] = alpha50 * closes[k] + (1 - alpha50) * ema50[k-1]
    ribbon_aligned = (ema20[idx] > ema50[idx]) and (ema50[idx] > ema200[idx])
    
    win_analysis.append({
        'dist_from_52w_pct': dist_from_52w,
        'ribbon_aligned': ribbon_aligned
    })

df_win = pd.DataFrame(win_analysis)
print("\n" + "="*80)
print("                    COMPARISON: WINS vs LOSSES                    ")
print("="*80)
print(f"Distance from 52-week High:")
print(f"   WINS   -> Avg distance: {df_win['dist_from_52w_pct'].mean():.2f}% | Near 52w High (<= 10%): {(df_win['dist_from_52w_pct'] <= 10).mean()*100:.1f}%")
print(f"   LOSSES -> Avg distance: {df_loss['dist_from_52w_pct'].mean():.2f}% | Near 52w High (<= 10%): {(df_loss['dist_from_52w_pct'] <= 10).mean()*100:.1f}%")

print(f"\nStage 2 EMA Ribbon Alignment (20 > 50 > 200):")
print(f"   WINS   -> Aligned: {df_win['ribbon_aligned'].mean()*100:.1f}%")
print(f"   LOSSES -> Aligned: {df_loss['ribbon_aligned'].mean()*100:.1f}%")

print("\n" + "="*80)
print("Sample of Loss-Making Stocks:")
print("="*80)
for _, r in df_loss.head(12).iterrows():
    print(f"{r['symbol']:<12} | Entry: {r['entry_date']} @ {r['entry_p']:>8.2f} | Dist 52w: {r['dist_from_52w_pct']:>5.1f}% | Ribbon: {str(r['ribbon_aligned']):<5} | Nifty: {r['nifty_pnl_pct']:>+5.2f}% | PnL: {r['net_pnl_pct']:>+5.2f}%")
