import os
import json
import numpy as np
import pandas as pd
from v2_rigorous_breakout_research import load_all_data, extract_breakout_candidates

stock_data, nifty_data = load_all_data()
df_cand = extract_breakout_candidates(stock_data, nifty_data)

trades_detailed = []
rule = {'min_pen': 0.2, 'min_rvol': 2.0, 'min_touches': 2}
friction = 0.0028

for idx, row in df_cand.iterrows():
    if not row['is_strong_candle'] or not row['is_not_extended'] or not row['no_immediate_rejection']:
        continue
    if row['pen_atr'] < rule['min_pen'] or row['rvol'] < rule['min_rvol'] or row['touches'] < rule['min_touches']:
        continue
        
    sym = row['symbol']
    d = stock_data[sym]
    mat = d['mat']
    dates = d['dates']
    ema20 = d['ema20']
    n = len(dates)
    
    sig_i = row['bar_index']
    entry_i = sig_i + 1
    if entry_i >= n: 
        continue
    
    entry_p = mat[entry_i, 0]
    cur_atr = row['cur_atr']
    ceil = row['ceil']
    floor = row['floor']
    breakout_bar_low = mat[sig_i, 2]
    breakout_bar_close = mat[sig_i, 3]
    breakout_bar_vol = mat[sig_i, 4]
    
    initial_stop = max(breakout_bar_low, entry_p - 1.0 * cur_atr)
    risk = entry_p - initial_stop
    if risk / entry_p > 0.05 or risk / entry_p < 0.015: 
        continue
    
    t1_p = entry_p + 1.5 * risk
    hit_t1 = False
    t1_ret = 0.0
    exit_date = dates[-1]
    exit_p = entry_p
    reason = 'Time Exit'
    
    for j in range(entry_i, min(n, entry_i + 45)):
        bj_o, bj_h, bj_l, bj_c = mat[j, 0], mat[j, 1], mat[j, 2], mat[j, 3]
        if not hit_t1:
            if bj_l <= initial_stop:
                exit_p = min(bj_o, initial_stop)
                exit_date = dates[j]
                net_pnl = (exit_p - entry_p) / entry_p - friction
                r_mult = (exit_p - entry_p) / risk
                reason = 'Stop Loss Hit'
                trades_detailed.append({
                    'symbol': sym, 'signal_date': row['signal_date'], 'entry_date': dates[entry_i],
                    'ceil': ceil, 'floor': floor, 'breakout_close': breakout_bar_close, 'entry_p': entry_p,
                    'stop_loss': initial_stop, 'risk_pct': (risk / entry_p) * 100,
                    't1_target': t1_p, 'exit_date': exit_date, 'exit_p': exit_p,
                    'pnl_pct': net_pnl * 100, 'r': r_mult, 'win': False, 'reason': reason,
                    'cap': row['cap'], 'rvol': row['rvol'], 'touches': row['touches'], 'nifty_bull': row['nifty_bull']
                })
                break
            elif bj_h >= t1_p:
                hit_t1 = True
                t1_ret = (t1_p - entry_p) / entry_p - friction
                initial_stop = entry_p * 1.003
        else:
            if bj_l <= initial_stop:
                exit_p = initial_stop
                exit_date = dates[j]
                net_pnl = 0.333 * t1_ret
                r_mult = 0.333 * 1.5
                reason = 'Breakeven Trailed'
                trades_detailed.append({
                    'symbol': sym, 'signal_date': row['signal_date'], 'entry_date': dates[entry_i],
                    'ceil': ceil, 'floor': floor, 'breakout_close': breakout_bar_close, 'entry_p': entry_p,
                    'stop_loss': initial_stop, 'risk_pct': (risk / entry_p) * 100,
                    't1_target': t1_p, 'exit_date': exit_date, 'exit_p': exit_p,
                    'pnl_pct': net_pnl * 100, 'r': r_mult, 'win': True, 'reason': reason,
                    'cap': row['cap'], 'rvol': row['rvol'], 'touches': row['touches'], 'nifty_bull': row['nifty_bull']
                })
                break
            if bj_c < ema20[j] and j + 1 < n:
                exit_p2 = mat[j+1, 0]
                exit_date = dates[j+1]
                t2_ret = (exit_p2 - entry_p) / entry_p - friction
                net_pnl = 0.333 * t1_ret + 0.667 * t2_ret
                r_mult = 0.333 * 1.5 + 0.667 * (exit_p2 - entry_p) / risk
                reason = '20 EMA Trailing Exit'
                trades_detailed.append({
                    'symbol': sym, 'signal_date': row['signal_date'], 'entry_date': dates[entry_i],
                    'ceil': ceil, 'floor': floor, 'breakout_close': breakout_bar_close, 'entry_p': entry_p,
                    'stop_loss': initial_stop, 'risk_pct': (risk / entry_p) * 100,
                    't1_target': t1_p, 'exit_date': exit_date, 'exit_p': exit_p2,
                    'pnl_pct': net_pnl * 100, 'r': r_mult, 'win': net_pnl > 0, 'reason': reason,
                    'cap': row['cap'], 'rvol': row['rvol'], 'touches': row['touches'], 'nifty_bull': row['nifty_bull']
                })
                break

df_det = pd.DataFrame(trades_detailed).drop_duplicates(subset=['entry_date', 'symbol'])
df_det.to_json('data/detailed_calls_for_user.json', orient='records', indent=2)
print('Total detailed trades saved:', len(df_det))

wins = df_det[df_det['win']].sort_values('pnl_pct', ascending=False)
losses = df_det[~df_det['win']].sort_values('pnl_pct', ascending=True)

print('\n=== SAMPLE WINS (Top Runners & Clean Breakouts) ===')
for idx, r in wins.head(8).iterrows():
    print(f"{r['symbol']} ({r['cap']}) | Breakout: {r['signal_date']} | Entry: {r['entry_date']} @ Rs {r['entry_p']:.2f} (Ceil: {r['ceil']:.2f}) | Stop: Rs {r['stop_loss']:.2f} (-{r['risk_pct']:.2f}%) | Exit: {r['exit_date']} @ Rs {r['exit_p']:.2f} | PnL: +{r['pnl_pct']:.2f}% ({r['r']:+.2f}R) | RVOL: {r['rvol']:.1f}x | {r['reason']}")

print('\n=== SAMPLE LOSSES (False Breakouts / Traps / Retest Failures) ===')
for idx, r in losses.head(8).iterrows():
    print(f"{r['symbol']} ({r['cap']}) | Breakout: {r['signal_date']} | Entry: {r['entry_date']} @ Rs {r['entry_p']:.2f} (Ceil: {r['ceil']:.2f}) | Stop: Rs {r['stop_loss']:.2f} (-{r['risk_pct']:.2f}%) | Exit: {r['exit_date']} @ Rs {r['exit_p']:.2f} | PnL: {r['pnl_pct']:.2f}% ({r['r']:+.2f}R) | RVOL: {r['rvol']:.1f}x | {r['reason']}")

# Also let's get some recent 2025/2026 OOS examples specifically
print('\n=== RECENT 2025-2026 OUT-OF-SAMPLE CALLS (WINS & LOSSES) ===')
oos_trades = df_det[df_det['entry_date'] >= '2025-09-16']
for idx, r in oos_trades.head(10).iterrows():
    outcome = 'WIN' if r['win'] else 'LOSS'
    print(f"[{outcome}] {r['symbol']} ({r['cap']}) | Breakout: {r['signal_date']} | Entry: {r['entry_date']} @ Rs {r['entry_p']:.2f} (Ceil: {r['ceil']:.2f}) | Stop: Rs {r['stop_loss']:.2f} (-{r['risk_pct']:.2f}%) | Exit: {r['exit_date']} @ Rs {r['exit_p']:.2f} | PnL: {r['pnl_pct']:+.2f}% ({r['r']:+.2f}R) | {r['reason']}")
