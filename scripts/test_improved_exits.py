"""
scripts/test_improved_exits.py
Testing Early Invalidation for Failed Breakouts + Profit Protection Ratchet
"""

import sys
sys.path.insert(0, '.')
import pandas as pd
import numpy as np
from scripts.test_proper_patterns import load_data, detect_pattern, OOS_SPLIT_DATE

FRICTION_DECIMAL = 0.004156

def run_simulation_improved(universe, nifty_df, 
                            early_cut=True, 
                            t1_r=1.5, 
                            t1_pct_take=0.50, 
                            be_ratchet_r=0.50, 
                            max_slots=10, 
                            min_score=75.0):
    all_dates = sorted(list(set(d for df in universe.values() for d in df['date'])))
    df_by_date = {sym: df.set_index('date') for sym, df in universe.items()}
    
    trades = []
    open_positions = []
    
    for day_idx, current_date in enumerate(all_dates):
        closed_today = []
        for pos in open_positions:
            sym = pos['sym']
            df = df_by_date[sym]
            if current_date not in df.index:
                pos['bars_held'] += 1
                continue
                
            bar = df.loc[current_date]
            b_open, b_high, b_low, b_close = bar['open'], bar['high'], bar['low'], bar['close']
            ema20 = bar['ema20']
            pos['bars_held'] += 1
            
            exit_occurred = False
            exit_price = 0.0
            exit_reason = ''
            
            # 1. Stop loss check
            if b_low <= pos['current_stop']:
                exit_occurred = True
                exit_price = min(b_open, pos['current_stop'])
                exit_reason = 'STOP_LOSS' if not pos['hit_t1'] else 'PROFIT_RATCHET'
                
            # 2. Early Invalidation: If within first 3 days, close drops below breakout level
            elif early_cut and not pos['hit_t1'] and pos['bars_held'] <= 3:
                if b_close < pos['breakout_level'] * 0.995:
                    # Invalidation triggered for next open
                    if pos.get('inval_pending', False):
                        exit_occurred = True
                        exit_price = b_open
                        exit_reason = 'EARLY_INVALIDATION'
                    else:
                        pos['inval_pending'] = True
                        
            # 3. Check Target 1 (+1.5R)
            if not exit_occurred and not pos['hit_t1'] and b_high >= pos['t1_target']:
                pos['hit_t1'] = True
                # Move stop to locked profit: entry + be_ratchet_r * risk
                pos['current_stop'] = max(pos['current_stop'], pos['fill_price'] + (be_ratchet_r * pos['risk_amt']))
                
            # 4. Trailing EMA20 after T1
            if not exit_occurred and pos['hit_t1']:
                if pos.get('ema_exit_signal', False):
                    exit_occurred = True
                    exit_price = b_open
                    exit_reason = 'EMA20_TRAIL'
                elif b_close < ema20:
                    pos['ema_exit_signal'] = True
                    
            # 5. Max hold 45 days
            if not exit_occurred and pos['bars_held'] >= 45:
                exit_occurred = True
                exit_price = b_close
                exit_reason = 'TIME_EXIT'
                
            if exit_occurred:
                if pos['hit_t1']:
                    t1_ret = (pos['t1_target'] - pos['fill_price']) / pos['fill_price']
                    t2_ret = (exit_price - pos['fill_price']) / pos['fill_price']
                    gross_ret = (t1_pct_take * t1_ret) + ((1.0 - t1_pct_take) * t2_ret)
                else:
                    gross_ret = (exit_price - pos['fill_price']) / pos['fill_price']
                    
                net_ret = gross_ret - FRICTION_DECIMAL
                r_mult = net_ret / pos['risk_pct']
                
                trades.append({
                    'sym': sym,
                    'entry_date': pos['entry_date'].strftime('%Y-%m-%d'),
                    'exit_date': current_date.strftime('%Y-%m-%d'),
                    'pattern': pos['pattern'],
                    'net_ret': net_ret,
                    'r_mult': r_mult,
                    'exit_reason': exit_reason,
                    'bars_held': pos['bars_held'],
                    'is_oos': pos['entry_date'].strftime('%Y-%m-%d') >= OOS_SPLIT_DATE
                })
                closed_today.append(pos)
                
        for pos in closed_today:
            open_positions.remove(pos)
            
        # Nifty regime check
        if nifty_df is not None and current_date in nifty_df.index:
            nifty_row = nifty_df.loc[current_date]
            if nifty_row['close'] < nifty_row['ema50']:
                continue
                
        available_slots = max_slots - len(open_positions)
        if available_slots <= 0:
            continue
            
        candidates = []
        for sym, df in universe.items():
            if any(p['sym'] == sym for p in open_positions):
                continue
            dt_idx = np.where(df['date'] == current_date)[0]
            if len(dt_idx) == 0:
                continue
            i = dt_idx[0]
            if i < 40 or i >= len(df) - 1:
                continue
                
            sig = detect_pattern(df, i, nifty_df)
            if sig and sig['score'] >= min_score:
                candidates.append((sym, sig, i))
                
        if not candidates:
            continue
            
        candidates.sort(key=lambda x: x[1]['score'], reverse=True)
        top_picks = candidates[:available_slots]
        
        for sym, sig, i in top_picks:
            df = universe[sym]
            next_bar = df.iloc[i+1]
            fill_price = next_bar['open']
            
            raw_stop = max(df.iloc[i]['low'], fill_price - 1.0 * sig['atr14'])
            risk_amt = fill_price - raw_stop
            risk_pct = risk_amt / fill_price
            
            if risk_pct < 0.008 or risk_pct > 0.045:
                continue
                
            t1_target = fill_price + (t1_r * risk_amt)
            
            open_positions.append({
                'sym': sym,
                'entry_date': next_bar['date'],
                'fill_price': fill_price,
                'breakout_level': sig['level'],
                'current_stop': raw_stop,
                't1_target': t1_target,
                'risk_amt': risk_amt,
                'risk_pct': risk_pct,
                'pattern': sig['pattern'],
                'hit_t1': False,
                'bars_held': 0
            })
            
    return trades

def eval_trades(trades, label):
    if not trades:
        print(f"[{label}] No trades.")
        return
    df_t = pd.DataFrame(trades)
    n = len(df_t)
    wins = df_t[df_t['net_ret'] > 0]
    losses = df_t[df_t['net_ret'] <= 0]
    wr = len(wins) / n * 100.0
    tot_gain = wins['net_ret'].sum() if len(wins) > 0 else 0.0
    tot_loss = abs(losses['net_ret'].sum()) if len(losses) > 0 else 1e-9
    pf = tot_gain / tot_loss
    avg_win = wins['net_ret'].mean() * 100.0 if len(wins) > 0 else 0.0
    avg_loss = losses['net_ret'].mean() * 100.0 if len(losses) > 0 else 0.0
    avg_r = df_t['r_mult'].mean()
    
    df_t['entry_dt'] = pd.to_datetime(df_t['entry_date'])
    df_t.sort_values('entry_dt', inplace=True)
    equity = [1000000.0]
    for r in df_t['net_ret']:
        pos_size = equity[-1] * 0.10
        equity.append(equity[-1] + pos_size * r)
    equity = np.array(equity)
    peaks = np.maximum.accumulate(equity)
    dd = (peaks - equity) / peaks * 100.0
    max_dd = dd.max()
    tot_ret = (equity[-1] / equity[0] - 1.0) * 100.0
    
    print(f"\n[{label}] Trades: {n} | WR: {wr:5.1f}% | PF: {pf:5.2f} | AvgR: {avg_r:+.2f}R | Win: +{avg_win:.2f}% | Loss: {avg_loss:.2f}% | Ret: {tot_ret:+.2f}% | DD: {max_dd:.2f}%")

if __name__ == '__main__':
    universe, nifty_df = load_data()
    print("Testing different exit parameter combinations...")
    for early_cut in [False, True]:
        for be_r in [0.2, 0.5, 0.8]:
            for t1_take in [0.33, 0.50]:
                label = f"EarlyCut={early_cut}, BeR={be_r}, T1Take={t1_take}"
                trades = run_simulation_improved(universe, nifty_df, early_cut=early_cut, be_ratchet_r=be_r, t1_pct_take=t1_take)
                eval_trades(trades, label)
