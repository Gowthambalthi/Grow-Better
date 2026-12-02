import json, os
import pandas as pd
import numpy as np

# Load 3-year NIFTYBEES daily data
with open('data/ohlcv_3y/NIFTYBEES.json', 'r') as fp:
    nifty_raw = json.load(fp)

df_nifty = pd.DataFrame(nifty_raw['candles'], columns=['dt', 'o', 'h', 'l', 'c', 'v'])
df_nifty['dt'] = pd.to_datetime(df_nifty['dt'])
df_nifty = df_nifty.set_index('dt')

with open('data/calibrated_1h_cup_trades.json') as fp:
    trades = json.load(fp)

print("="*110)
print(f"{'SYMBOL':12s} | {'DATE':16s} | {'TYPE':7s} | {'NET %':7s} | {'RS 60d':8s} | {'RS LINE HIGH?':14s} | {'CLIMAX RUN?':12s} | {'VERDICT':15s}")
print("="*110)

filtered_trades = []

for t in trades:
    sym = t['symbol']
    dt_str = t['date']
    t_dt = pd.to_datetime(dt_str)
    
    f_path = f'data/ohlcv_1m_full/{sym}.json'
    f_path_3y = f'data/ohlcv_3y/{sym}.json'
    s_daily = None
    
    if os.path.exists(f_path_3y):
        try:
            with open(f_path_3y, 'r') as sfp:
                s_raw = json.load(sfp)
            s_df = pd.DataFrame(s_raw['candles'], columns=['dt', 'o', 'h', 'l', 'c', 'v'])
            s_df['dt'] = pd.to_datetime(s_df['dt'])
            s_daily = s_df.set_index('dt')
        except: pass
            
    if s_daily is None and os.path.exists(f_path):
        try:
            with open(f_path, 'r') as sfp:
                s_raw = json.load(sfp)
            s_df = pd.DataFrame(s_raw['candles'], columns=['dt', 'o', 'h', 'l', 'c', 'v'])
            s_df['dt'] = pd.to_datetime(s_df['dt'])
            s_df = s_df.set_index('dt')
            s_daily = s_df.resample('1D').agg({'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last'}).dropna()
        except: pass
            
    if s_daily is not None:
        merged = pd.DataFrame({'stock': s_daily['c'], 'nifty': df_nifty['c']}).dropna()
        merged_sub = merged.loc[:t_dt]
        
        if len(merged_sub) >= 45:
            merged_sub = merged_sub.copy()
            merged_sub['rs_line'] = merged_sub['stock'] / merged_sub['nifty']
            
            # RS 60d Outperformance
            s_ret = (merged_sub['stock'].iloc[-1] - merged_sub['stock'].iloc[-45]) / merged_sub['stock'].iloc[-45] * 100
            n_ret = (merged_sub['nifty'].iloc[-1] - merged_sub['nifty'].iloc[-45]) / merged_sub['nifty'].iloc[-45] * 100
            rs_outperf = s_ret - n_ret
            
            # RS Line High: Is current RS line >= 97% of its 45-day high?
            rs_45_max = merged_sub['rs_line'].iloc[-45:].max()
            cur_rs = merged_sub['rs_line'].iloc[-1]
            rs_at_high = cur_rs >= rs_45_max * 0.97
            
            # Climax run check: stock gained > 75% in 45 days (overextended)
            is_climax = s_ret > 75.0
            
            # Quantitative Pass Rule:
            # 1. RS outperformance >= 15% (Leading Nifty)
            # 2. RS Line at or near highs (>= 97% of 45d high)
            # 3. NOT a climax exhausted run (< 75% gain in 45d)
            passes_rs_gate = (rs_outperf >= 15.0) and rs_at_high and not is_climax
            
            t_type = "WIN" if t['net_pct'] > 0 else "LOSS"
            verdict = "KEPT" if passes_rs_gate else "FILTERED OUT"
            
            if passes_rs_gate:
                filtered_trades.append(t)
                
            rs_hi_str = "YES" if rs_at_high else "NO"
            climax_str = "YES (>75%)" if is_climax else "NO"
            print(f"{sym:12s} | {dt_str:16s} | {t_type:7s} | {t['net_pct']:+6.2f}% | {rs_outperf:+7.1f}% | {rs_hi_str:14s} | {climax_str:12s} | {verdict:15s}")

print("="*110)
print(f"BEFORE RS FILTER: {len(trades)} trades | Wins: {len([t for t in trades if t['net_pct']>0])} | Losses: {len([t for t in trades if t['net_pct']<=0])}")
f_wins = [t for t in filtered_trades if t['net_pct'] > 0]
f_losses = [t for t in filtered_trades if t['net_pct'] <= 0]
f_wr = len(f_wins) / (len(filtered_trades) + 1e-9) * 100
f_gw = sum(t['net_pct'] for t in f_wins)
f_gl = abs(sum(t['net_pct'] for t in f_losses))
f_pf = f_gw / (f_gl + 1e-9)

print(f"AFTER RS FILTER:  {len(filtered_trades)} trades | Wins: {len(f_wins)} | Losses: {len(f_losses)} | Win Rate: {f_wr:.1f}%")
print(f"PROFIT FACTOR JUMP: {f_pf:.2f} (from 1.37)")
print(f"NET RETURN: {sum(t['net_pct'] for t in filtered_trades):+.2f}%")
