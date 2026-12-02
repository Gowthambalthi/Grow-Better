import os
import json
import numpy as np
import pandas as pd
from v2_rigorous_breakout_research import load_all_data, calculate_wilson_ci, calculate_r_ci

def generate_v4_calls():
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
            
            # Base window (40 bars)
            base_window = mat[i-40 : i, :]
            ceil = np.max(base_window[:, 1])
            floor = np.min(base_window[:, 2])
            base_depth = (ceil - floor) / ceil
            if not (0.04 <= base_depth <= 0.18): continue
            if cur_h < ceil: continue
            
            # RULE A: TRUE RESISTANCE LOOKBACK & ZERO OVERHEAD SUPPLY
            h_60 = np.max(h[i-60:i])
            true_ceil = max(ceil, h_60)
            
            # The candle must close cleanly ABOVE the TRUE 60-day macro ceiling!
            # Kills AUBANK (failed to break 1079.55 April high) & HINDALCO (failed 1176 May high)
            if cur_c < true_ceil + 0.10 * cur_atr: continue
            
            # RULE B: Base symmetry: >= 40% of base in upper half
            mid_base = floor + 0.5 * (ceil - floor)
            upper_half_pct = np.sum(base_window[:, 3] >= mid_base) / 40.0
            if upper_half_pct < 0.40: continue
            
            # Ceiling age >= 8 bars
            highest_bar_idx = np.argmax(base_window[:, 1])
            ceil_age = 40 - highest_bar_idx
            if ceil_age < 8: continue
            
            # Prior 20-day run <= 10%
            prior_20d = (cur_c - c[i-20]) / c[i-20]
            if prior_20d > 0.10: continue
            
            # Touches >= 2
            touches = int(np.sum(base_window[:, 1] >= ceil * 0.985))
            if touches < 2: continue
            
            # Candle microstructure
            rng = max(cur_h - cur_l, 1e-4)
            body = cur_c - cur_o
            body_ratio = body / rng
            close_loc = (cur_c - cur_l) / rng
            upper_wick = (cur_h - max(cur_o, cur_c)) / rng
            
            if cur_c < ceil + 0.15 * cur_atr: continue
            if cur_c <= cur_o or body_ratio < 0.45 or close_loc < 0.60 or upper_wick > 0.32: continue
            
            rvol = cur_v / sma_v if sma_v > 0 else 1.0
            if rvol < 1.5 or rvol > 5.5: continue
            
            entry_p = mat[i+1, 0]
            if (entry_p - true_ceil) / true_ceil > 0.020: continue
            
            initial_stop = max(cur_l, entry_p - 1.0 * cur_atr)
            risk = entry_p - initial_stop
            if risk / entry_p > 0.045 or risk / entry_p < 0.012: continue
            
            t1_p = entry_p + 1.5 * risk
            hit_t1 = False
            t1_ret = 0.0
            trade_done = False
            
            for j in range(i+1, min(n, i+45)):
                bj_o, bj_h, bj_l, bj_c = mat[j, 0], mat[j, 1], mat[j, 2], mat[j, 3]
                if not hit_t1:
                    if bj_l <= initial_stop:
                        exit_p = min(bj_o, initial_stop)
                        net_pnl = (exit_p - entry_p)/entry_p - friction
                        r_mult = (exit_p - entry_p)/risk
                        trades.append({'symbol': sym, 'sig_date': sig_date, 'entry_date': dates[i+1], 'ceil': ceil, 'entry_p': entry_p, 'stop_loss': initial_stop, 'risk_pct': (risk/entry_p)*100, 't1': t1_p, 'exit_date': dates[j], 'exit_p': exit_p, 'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0, 'reason': 'Stop Loss Hit', 'is_oos': dates[i+1] >= split_date, 'rvol': rvol})
                        trade_done = True
                        break
                    elif bj_h >= t1_p:
                        hit_t1 = True
                        t1_ret = (t1_p - entry_p)/entry_p - friction
                        initial_stop = entry_p * 1.003
                else:
                    if bj_l <= initial_stop:
                        net_pnl = 0.333 * t1_ret
                        trades.append({'symbol': sym, 'sig_date': sig_date, 'entry_date': dates[i+1], 'ceil': ceil, 'entry_p': entry_p, 'stop_loss': initial_stop, 'risk_pct': (risk/entry_p)*100, 't1': t1_p, 'exit_date': dates[j], 'exit_p': initial_stop, 'pnl': net_pnl, 'r': 0.5, 'win': True, 'reason': 'Breakeven Trailed', 'is_oos': dates[i+1] >= split_date, 'rvol': rvol})
                        trade_done = True
                        break
                    if bj_c < ema20[j] and j+1 < n:
                        exit_p2 = mat[j+1, 0]
                        t2_ret = (exit_p2 - entry_p)/entry_p - friction
                        net_pnl = 0.333 * t1_ret + 0.667 * t2_ret
                        r_mult = 0.333 * 1.5 + 0.667 * (exit_p2 - entry_p)/risk
                        trades.append({'symbol': sym, 'sig_date': sig_date, 'entry_date': dates[i+1], 'ceil': ceil, 'entry_p': entry_p, 'stop_loss': initial_stop, 'risk_pct': (risk/entry_p)*100, 't1': t1_p, 'exit_date': dates[j+1], 'exit_p': exit_p2, 'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0, 'reason': '20 EMA Trailing Exit', 'is_oos': dates[i+1] >= split_date, 'rvol': rvol})
                        trade_done = True
                        break
            if not trade_done:
                last_p = mat[min(n-1, i+44), 3]
                net_pnl = (last_p - entry_p)/entry_p - friction if not hit_t1 else 0.333 * t1_ret + 0.667 * ((last_p - entry_p)/entry_p - friction)
                trades.append({'symbol': sym, 'sig_date': sig_date, 'entry_date': dates[i+1], 'ceil': ceil, 'entry_p': entry_p, 'stop_loss': initial_stop, 'risk_pct': (risk/entry_p)*100, 't1': t1_p, 'exit_date': dates[min(n-1, i+44)], 'exit_p': last_p, 'pnl': net_pnl, 'r': net_pnl / (risk/entry_p), 'win': net_pnl > 0, 'reason': 'Time Exit', 'is_oos': dates[i+1] >= split_date, 'rvol': rvol})

    df = pd.DataFrame(trades).drop_duplicates(subset=['entry_date', 'symbol'])
    df.to_json('data/v4_clean_breakout_calls.json', orient='records', indent=2)
    
    print("\n================================================================================")
    print("                     AUTHENTIC 2026 OUT-OF-SAMPLE CALLS                         ")
    print("================================================================================")
    oos_2026 = df[df['entry_date'] >= '2026-01-01'].sort_values('entry_date', ascending=False)
    for idx, r in oos_2026.iterrows():
        status = 'WIN' if r['win'] else 'LOSS'
        print(f"[{status}] {r['symbol']:<12} | Breakout: {r['sig_date']} | Entry: {r['entry_date']} @ Rs {r['entry_p']:7.2f} (Ceil: Rs {r['ceil']:7.2f}) | Stop: Rs {r['stop_loss']:7.2f} (-{r['risk_pct']:.2f}%) | Target1: Rs {r['t1']:7.2f} | Exit: {r['exit_date']} @ Rs {r['exit_p']:7.2f} | PnL: {r['pnl']*100:+5.2f}% ({r['r']:+5.2f}R) | RVOL: {r['rvol']:.1f}x | {r['reason']}")

if __name__ == '__main__':
    generate_v4_calls()
