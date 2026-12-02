import os
import sys
import json
import math
import numpy as np
import pandas as pd

sys.path.append(os.path.abspath('scripts'))
sys.path.append(os.path.abspath('.'))
from v2_rigorous_breakout_research import load_all_data, calculate_wilson_ci, calculate_r_ci

def run_mfe_mae_analysis():
    stock_data, nifty_data = load_all_data()
    split_date = '2025-09-16'
    friction = 0.0028
    
    trades = []
    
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
            if cur_h < ceil: continue
            
            # 1. Overhead Supply Gate & TRUE MACRO CEILING: 60d high
            h_60 = np.max(h[i-60:i])
            true_ceil = max(ceil, h_60)
            
            # The close must genuinely clear the TRUE 60-day ceiling!
            # Permanently eliminates AUBANK (double top against April high 1079.55) and HINDALCO
            if cur_c < true_ceil + 0.10 * cur_atr: continue
            
            # 2. Base Symmetry: Upper half >= 40%
            mid_base = floor + 0.5 * (ceil - floor)
            upper_half_pct = np.sum(base_window[:, 3] >= mid_base) / 40.0
            if upper_half_pct < 0.40: continue
            
            # 3. Mature Ceiling Age >= 8 bars
            highest_bar_idx = np.argmax(base_window[:, 1])
            ceil_age = 40 - highest_bar_idx
            if ceil_age < 8: continue
            
            # 4. Anti-Runaway: Prior 20-day run <= 10%
            prior_20d = (cur_c - c[i-20]) / c[i-20]
            if prior_20d > 0.10: continue
            
            # 5. Touches >= 2
            touches = int(np.sum(base_window[:, 1] >= ceil * 0.985))
            if touches < 2: continue
            
            # 6. Breakout Candle
            rng = max(cur_h - cur_l, 1e-4)
            body = cur_c - cur_o
            body_ratio = body / rng
            close_loc = (cur_c - cur_l) / rng
            upper_wick = (cur_h - max(cur_o, cur_c)) / rng
            
            if cur_c < ceil + 0.15 * cur_atr: continue
            if cur_c <= cur_o or body_ratio < 0.45 or close_loc < 0.60 or upper_wick > 0.32: continue
            
            # 7. RVOL
            rvol = cur_v / sma_v if sma_v > 0 else 1.0
            if rvol < 1.5 or rvol > 5.5: continue
            
            # Next day execution
            entry_p = mat[i+1, 0]
            entry_date = dates[i+1]
            if (entry_p - true_ceil) / true_ceil > 0.025: continue
            
            initial_stop = max(cur_l, entry_p - 1.0 * cur_atr)
            risk = entry_p - initial_stop
            if risk / entry_p > 0.045 or risk / entry_p < 0.012: continue
            
            t1_p = entry_p + 1.5 * risk
            
            # Forward Excursion measurement over 1, 3, 5, 10, 20 bars
            forward_bars = min(20, n - (i + 1))
            fwd_mfe_pct = []
            fwd_mae_pct = []
            fwd_mfe_r = []
            fwd_mae_r = []
            
            for k in [1, 2, 3, 5, 10, 20]:
                if k <= forward_bars:
                    k_high = np.max(h[i+1 : i+1+k])
                    k_low = np.min(l[i+1 : i+1+k])
                    fwd_mfe_pct.append((k_high - entry_p) / entry_p * 100)
                    fwd_mae_pct.append((k_low - entry_p) / entry_p * 100)
                    fwd_mfe_r.append((k_high - entry_p) / risk)
                    fwd_mae_r.append((k_low - entry_p) / risk)
                else:
                    fwd_mfe_pct.append(np.nan)
                    fwd_mae_pct.append(np.nan)
                    fwd_mfe_r.append(np.nan)
                    fwd_mae_r.append(np.nan)
            
            # Simulated Trade Execution
            hit_t1 = False
            trade_done = False
            exit_p = 0.0
            exit_date = ''
            exit_reason = ''
            net_pnl = 0.0
            r_mult = 0.0
            
            # Tracking MFE and MAE during trade lifetime
            trade_highs = []
            trade_lows = []
            mae_before_t1 = 0.0 # Min adverse move before hitting T1
            t1_reached = False
            
            for j in range(i+1, min(n, i+45)):
                bj_o, bj_h, bj_l, bj_c = mat[j, 0], mat[j, 1], mat[j, 2], mat[j, 3]
                trade_highs.append(bj_h)
                trade_lows.append(bj_l)
                
                if not t1_reached:
                    adverse_so_far = (min(trade_lows) - entry_p) / risk
                    mae_before_t1 = min(mae_before_t1, adverse_so_far)
                    if bj_h >= t1_p:
                        t1_reached = True
                
                if not hit_t1:
                    if bj_l <= initial_stop:
                        exit_p = min(bj_o, initial_stop)
                        net_pnl = (exit_p - entry_p)/entry_p - friction
                        r_mult = (exit_p - entry_p)/risk
                        exit_date = dates[j]
                        exit_reason = 'Stop Loss Hit'
                        trade_done = True
                        break
                    elif bj_h >= t1_p:
                        hit_t1 = True
                        # Trail to breakeven + half ATR
                        cur_stop = entry_p + 0.5 * cur_atr
                else:
                    cur_stop = max(cur_stop, ema20[j])
                    if bj_l <= cur_stop:
                        exit_p = min(bj_o, cur_stop)
                        net_pnl = (exit_p - entry_p)/entry_p - friction
                        r_mult = (exit_p - entry_p)/risk
                        exit_date = dates[j]
                        exit_reason = 'Breakeven Trailed' if exit_p <= entry_p * 1.01 else '20 EMA Trailing Exit'
                        trade_done = True
                        break
            
            if not trade_done and len(trade_highs) > 0:
                last_j = min(n-1, i+44)
                exit_p = c[last_j]
                net_pnl = (exit_p - entry_p)/entry_p - friction
                r_mult = (exit_p - entry_p)/risk
                exit_date = dates[last_j]
                exit_reason = 'Time Expired (45d)'
            
            trade_mfe_p = max(trade_highs)
            trade_mae_p = min(trade_lows)
            mfe_pct = (trade_mfe_p - entry_p) / entry_p * 100
            mae_pct = (trade_mae_p - entry_p) / entry_p * 100
            mfe_r = (trade_mfe_p - entry_p) / risk
            mae_r = (trade_mae_p - entry_p) / risk
            
            # Classification into the 4 Breakout Categories:
            # 1. Immediate Failure: MFE < 1.0R and Net PnL <= 0 (trapped immediately)
            # 2. Valid but Later Failed: MFE >= 1.0R and Net PnL <= 0 (real edge initially, but reversed)
            # 3. Successful: Net PnL > 0 and MFE < 3.0R
            # 4. Exceptional: Net PnL > 0 and MFE >= 3.0R (or PnL >= +2.5R)
            if net_pnl <= 0:
                if mfe_r < 1.0 and mfe_pct < 2.0:
                    cat = 'Immediate Failure'
                else:
                    cat = 'Valid but Later Failed'
            else:
                if mfe_r >= 3.0 or r_mult >= 2.0:
                    cat = 'Exceptional'
                else:
                    cat = 'Successful'
                    
            trades.append({
                'symbol': sym,
                'sig_date': sig_date,
                'entry_date': entry_date,
                'entry_p': entry_p,
                'ceil': ceil,
                'stop_loss': initial_stop,
                'risk_pct': (risk / entry_p) * 100,
                't1': t1_p,
                'exit_date': exit_date,
                'exit_p': exit_p,
                'exit_reason': exit_reason,
                'net_pnl': net_pnl,
                'r_mult': r_mult,
                'win': net_pnl > 0,
                'is_oos': entry_date >= split_date,
                'rvol': rvol,
                'mfe_pct': mfe_pct,
                'mae_pct': mae_pct,
                'mfe_r': mfe_r,
                'mae_r': mae_r,
                'mae_before_t1_r': mae_before_t1,
                'fwd_mfe_pct_5d': fwd_mfe_pct[3] if len(fwd_mfe_pct) > 3 else mfe_pct,
                'fwd_mae_pct_5d': fwd_mae_pct[3] if len(fwd_mae_pct) > 3 else mae_pct,
                'fwd_mfe_r_5d': fwd_mfe_r[3] if len(fwd_mfe_r) > 3 else mfe_r,
                'fwd_mae_r_5d': fwd_mae_r[3] if len(fwd_mae_r) > 3 else mae_r,
                'fwd_mfe_r_10d': fwd_mfe_r[4] if len(fwd_mfe_r) > 4 else mfe_r,
                'fwd_mae_r_10d': fwd_mae_r[4] if len(fwd_mae_r) > 4 else mae_r,
                'category': cat
            })
            
    print(f"Total Trades Analyzed: {len(trades)}")
    with open('data/breakout_mfe_mae_results.json', 'w') as f:
        json.dump(trades, f, indent=2, default=float)
        
    return trades

if __name__ == '__main__':
    run_mfe_mae_analysis()
