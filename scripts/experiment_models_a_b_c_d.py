import os
import sys
import json
import math
import numpy as np
import pandas as pd

sys.path.append(os.path.abspath('scripts'))
sys.path.append(os.path.abspath('.'))
from v2_rigorous_breakout_research import load_all_data, calculate_wilson_ci, calculate_r_ci, max_drawdown

def run_experiment():
    stock_data, nifty_data = load_all_data()
    split_date = '2025-09-16'
    friction = 0.0028
    
    # 1. First collect all valid breakout signals
    signals = []
    
    for sym, d in stock_data.items():
        if d['cap'] != 'Large Cap': continue
        mat, dates, v_sma, atr, ema20, ema200 = d['mat'], d['dates'], d['v_sma'], d['atr'], d['ema20'], d['ema200']
        n = len(dates)
        c, o, h, l, v = mat[:, 3], mat[:, 0], mat[:, 1], mat[:, 2], mat[:, 4]
        
        for i in range(60, n - 25):
            sig_date = dates[i]
            if nifty_data and sig_date in nifty_data:
                if nifty_data[sig_date][0] < nifty_data[sig_date][1]: continue
                
            cur_c, cur_o, cur_h, cur_l, cur_v = c[i], o[i], h[i], l[i], v[i]
            sma_v, cur_atr = v_sma[i], atr[i]
            if np.isnan(sma_v) or sma_v < 15000 or np.isnan(cur_atr) or cur_atr <= 0: continue
            if cur_c < ema200[i]: continue
            
            # Base window 40 bars
            base_window = mat[i-40 : i, :]
            ceil = np.max(base_window[:, 1])
            floor = np.min(base_window[:, 2])
            base_depth = (ceil - floor) / ceil
            if not (0.04 <= base_depth <= 0.18): continue
            
            # True 60-day resistance
            h_60 = np.max(h[i-60:i])
            true_ceil = max(ceil, h_60)
            if cur_c < true_ceil + 0.10 * cur_atr: continue
            
            # Base symmetry
            mid_base = floor + 0.5 * (true_ceil - floor)
            upper_half_pct = np.sum(c[i-40:i] >= mid_base) / 40.0
            if upper_half_pct < 0.40: continue
            
            # Ceiling age >= 8 bars
            ceil_bar_idx = np.argmax(h[i-60:i])
            ceil_age = 60 - ceil_bar_idx
            if ceil_age < 8: continue
            
            # Anti-Runaway
            prior_20d = (cur_c - c[i-20]) / c[i-20]
            if prior_20d > 0.10: continue
            
            # Touches >= 2 near ceiling
            touches = int(np.sum(h[i-60:i] >= true_ceil * 0.985))
            if touches < 2: continue
            
            # Candle microstructure
            rng = max(cur_h - cur_l, 1e-4)
            body = cur_c - cur_o
            body_ratio = body / rng
            close_loc = (cur_c - cur_l) / rng
            upper_wick = (cur_h - max(cur_o, cur_c)) / rng
            
            if cur_c <= cur_o or body_ratio < 0.45 or close_loc < 0.60 or upper_wick > 0.32: continue
            
            # RVOL
            rvol = cur_v / sma_v if sma_v > 0 else 1.0
            if rvol < 1.5 or rvol > 5.5: continue
            
            # Entry Day t+1 Open
            entry_p = mat[i+1, 0]
            entry_date = dates[i+1]
            if (entry_p - true_ceil) / true_ceil > 0.020: continue
            
            initial_stop = max(cur_l, entry_p - 1.0 * cur_atr)
            risk = entry_p - initial_stop
            if risk / entry_p > 0.045 or risk / entry_p < 0.012: continue
            
            signals.append({
                'symbol': sym,
                'sig_idx': i,
                'sig_date': sig_date,
                'entry_idx': i + 1,
                'entry_date': entry_date,
                'entry_p': entry_p,
                'true_ceil': true_ceil,
                'cur_atr': cur_atr,
                'initial_stop': initial_stop,
                'risk': risk,
                'is_oos': entry_date >= split_date,
                'mat': mat,
                'dates': dates,
                'ema20': ema20,
                'n': n,
                'rvol': rvol
            })
            
    print(f"Total Qualified Signals across Universe: {len(signals)}")
    
    # Run the 4 Models
    def simulate_trade(sig, model_type):
        mat = sig['mat']
        dates = sig['dates']
        ema20 = sig['ema20']
        n = sig['n']
        i = sig['sig_idx']
        entry_idx = sig['entry_idx']
        entry_p = sig['entry_p']
        risk = sig['risk']
        cur_atr = sig['cur_atr']
        
        # Stop loss definitions
        if model_type in ['A', 'B']:
            stop_loss = sig['initial_stop'] # -1.0R
            stop_dist = risk
        elif model_type in ['C', 'D']:
            stop_dist = 0.65 * risk
            stop_loss = entry_p - stop_dist # -0.65R stop
            
        t1_p = entry_p + 1.5 * risk # Target 1 is +1.5R (based on original risk)
        
        # State variables
        be_active = False
        reached_1r = False
        hit_t1 = False
        t1_ret = 0.0
        
        exit_p = 0.0
        exit_date = ''
        exit_reason = ''
        
        for j in range(entry_idx, min(n, entry_idx + 45)):
            bj_o, bj_h, bj_l, bj_c = mat[j, 0], mat[j, 1], mat[j, 2], mat[j, 3]
            
            # CURRENT BAR STOP LEVEL
            # In Model B & D: If reached_1r was flagged on a PREVIOUS bar (k < j), BE stop is active!
            current_active_stop = stop_loss
            if model_type in ['B', 'D'] and be_active:
                current_active_stop = max(current_active_stop, entry_p)
                
            # Check Stop Loss hit first if gap down, or if low pierces stop
            if not hit_t1:
                if bj_l <= current_active_stop:
                    exit_p = min(bj_o, current_active_stop)
                    exit_date = dates[j]
                    if current_active_stop == entry_p:
                        exit_reason = 'Breakeven Next-Bar Stop'
                    elif model_type in ['C', 'D']:
                        exit_reason = 'MAE -0.65R Cut'
                    else:
                        exit_reason = 'Initial -1.0R Stop Hit'
                    break
                    
                # Check if High hits T1
                if bj_h >= t1_p:
                    hit_t1 = True
                    t1_ret = (t1_p - entry_p) / entry_p - friction
                    current_active_stop = max(current_active_stop, entry_p * 1.003)
                    
                # Model B & D: Check if High reaches +1.0R TODAY.
                # If yes, set be_active = True for TOMORROW (NEXT BAR)!
                if model_type in ['B', 'D'] and not be_active:
                    if bj_h >= entry_p + 1.0 * risk:
                        # Confirmed at today's close -> active starting NEXT bar (j+1)
                        be_active = True
            else:
                # After T1 hit: 1/3 banked, 2/3 trailed on 20 EMA
                trail_stop = max(entry_p * 1.003, ema20[j])
                if bj_l <= trail_stop:
                    exit_p = min(bj_o, trail_stop)
                    exit_date = dates[j]
                    exit_reason = 'Breakeven Trailed' if exit_p <= entry_p * 1.01 else '20 EMA Trailing Exit'
                    break
                if bj_c < ema20[j] and j + 1 < n:
                    exit_p2 = mat[j+1, 0]
                    exit_date = dates[j+1]
                    exit_reason = '20 EMA Trailing Exit'
                    t2_ret = (exit_p2 - entry_p) / entry_p - friction
                    net_pnl = 0.333 * t1_ret + 0.667 * t2_ret
                    r_mult = 0.333 * 1.5 + 0.667 * (exit_p2 - entry_p) / risk
                    return {
                        'symbol': sig['symbol'],
                        'entry_date': sig['entry_date'],
                        'entry_p': entry_p,
                        'exit_date': exit_date,
                        'exit_p': exit_p2,
                        'net_pnl': net_pnl,
                        'r_mult': r_mult,
                        'win': net_pnl > 0,
                        'exit_reason': exit_reason,
                        'is_oos': sig['is_oos']
                    }
                    
        if exit_p == 0.0:
            last_j = min(n - 1, entry_idx + 44)
            exit_p = mat[last_j, 3]
            exit_date = dates[last_j]
            exit_reason = 'Time Expired (45d)'
            
        if not hit_t1:
            net_pnl = (exit_p - entry_p) / entry_p - friction
            r_mult = (exit_p - entry_p) / risk
        else:
            t2_ret = (exit_p - entry_p) / entry_p - friction
            net_pnl = 0.333 * t1_ret + 0.667 * t2_ret
            r_mult = 0.333 * 1.5 + 0.667 * (exit_p - entry_p) / risk
            
        return {
            'symbol': sig['symbol'],
            'entry_date': sig['entry_date'],
            'entry_p': entry_p,
            'exit_date': exit_date,
            'exit_p': exit_p,
            'net_pnl': net_pnl,
            'r_mult': r_mult,
            'win': net_pnl > 0,
            'exit_reason': exit_reason,
            'is_oos': sig['is_oos']
        }

    results = {}
    for m in ['A', 'B', 'C', 'D']:
        m_trades = [simulate_trade(s, m) for s in signals]
        results[m] = m_trades
        
    # Compute Statistics for each model
    def compute_metrics(trades):
        total = len(trades)
        if total == 0: return {}
        wins = [t for t in trades if t['win']]
        losses = [t for t in trades if not t['win']]
        
        win_rate = len(wins) / total * 100
        p_hat, w_low, w_high = calculate_wilson_ci(len(wins), total)
        
        pos_pnls = [t['net_pnl'] for t in wins]
        neg_pnls = [abs(t['net_pnl']) for t in losses]
        
        gross_profit = sum(pos_pnls)
        gross_loss = sum(neg_pnls)
        pf = gross_profit / gross_loss if gross_loss > 0 else 999.0
        
        r_list = [t['r_mult'] for t in trades]
        mean_r, r_low, r_high = calculate_r_ci(r_list)
        
        avg_win_pct = np.mean(pos_pnls) * 100 if len(pos_pnls) > 0 else 0.0
        avg_loss_pct = np.mean([t['net_pnl'] for t in losses]) * 100 if len(losses) > 0 else 0.0
        
        # Equity curve & Max DD
        eq = np.cumprod(1.0 + np.array([t['net_pnl'] for t in trades]))
        mdd = max_drawdown(eq) * 100
        cagr = (eq[-1] ** (252.0 / (len(trades) * 20.0)) - 1.0) * 100 if len(trades) > 0 and eq[-1] > 0 else 0.0
        
        return {
            'total': total,
            'wins': len(wins),
            'win_rate': win_rate,
            'wilson_ci': (w_low * 100, w_high * 100),
            'pf': pf,
            'mean_r': mean_r,
            'r_ci': (r_low, r_high),
            'avg_win': avg_win_pct,
            'avg_loss': avg_loss_pct,
            'mdd': mdd,
            'cum_ret': (eq[-1] - 1.0) * 100,
            'r_list': r_list
        }
        
    summary = {}
    for m in ['A', 'B', 'C', 'D']:
        all_m = compute_metrics(results[m])
        train_m = compute_metrics([t for t in results[m] if not t['is_oos']])
        oos_m = compute_metrics([t for t in results[m] if t['is_oos']])
        summary[m] = {
            'all': all_m,
            'train': train_m,
            'oos': oos_m,
            'trades': results[m]
        }
        
    with open('data/model_comparison_a_b_c_d.json', 'w') as f:
        json.dump({
            m: {
                'all': {k: v for k, v in summary[m]['all'].items() if k != 'r_list'},
                'train': {k: v for k, v in summary[m]['train'].items() if k != 'r_list'},
                'oos': {k: v for k, v in summary[m]['oos'].items() if k != 'r_list'},
                'trades': summary[m]['trades']
            } for m in ['A', 'B', 'C', 'D']
        }, f, indent=2, default=float)
        
    return summary

if __name__ == '__main__':
    run_experiment()
