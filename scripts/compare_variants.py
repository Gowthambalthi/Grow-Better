import os
import json
import numpy as np
import pandas as pd
from v2_rigorous_breakout_research import load_all_data, calculate_wilson_ci, calculate_r_ci

def compare_anti_exhaustion_variants():
    stock_data, nifty_data = load_all_data()
    split_date = '2025-09-16'
    friction = 0.0028
    
    # We test 3 variants of the Anti-Exhaustion Engine on Large Caps + NIFTY Bull:
    # V1: Champion from v2 research (RVOL 2.0x+, no volume ceiling, 20 EMA runner)
    # V2: V1 + Climax Exhaustion Filter (RVOL capped at 4.5x, max gap 2.5%, max entry pocket ceil + 0.6 ATR)
    # V3: V2 + Retest Tolerance (Stop at max(Breakout Low, Entry - 1.0 ATR), exit only if Close < Ceil - 0.5 ATR)
    
    for variant_name, rvol_max, max_entry_ext, use_rejection_cut in [
        ("Baseline Champion (No Vol Cap)", 100.0, 100.0, False),
        ("Calibrated Anti-Exhaustion (RVOL 2-4.5x + Anti-Chase <= 2.5%)", 4.5, 0.025, False),
        ("Calibrated + Day 2 Emergency Cut", 4.5, 0.025, True)
    ]:
        trades = []
        for sym, d in stock_data.items():
            if d['cap'] != 'Large Cap': continue
            mat, dates, v_sma, atr, ema20, ema200 = d['mat'], d['dates'], d['v_sma'], d['atr'], d['ema20'], d['ema200']
            n = len(dates)
            
            for i in range(50, n - 25):
                sig_date = dates[i]
                if nifty_data and sig_date in nifty_data:
                    if nifty_data[sig_date][0] < nifty_data[sig_date][1]: continue
                    
                o, h, l, c, v = mat[i, 0], mat[i, 1], mat[i, 2], mat[i, 3], mat[i, 4]
                sma_v, cur_atr = v_sma[i], atr[i]
                if np.isnan(sma_v) or sma_v < 15000 or np.isnan(cur_atr) or cur_atr <= 0: continue
                if c < ema200[i]: continue
                
                base_window = mat[max(0, i-40) : i, :]
                ceil = np.max(base_window[:, 1])
                floor = np.min(base_window[:, 2])
                base_depth = (ceil - floor) / ceil
                if not (0.04 <= base_depth <= 0.20): continue
                if h < ceil: continue
                touches = int(np.sum(base_window[:, 1] >= ceil * 0.985))
                if touches < 2: continue
                
                rng = max(h - l, 1e-4)
                body = c - o
                if (c - o) <= 0 or (c - l)/rng < 0.65 or body/rng < 0.50: continue
                if c < ceil + 0.20 * cur_atr: continue
                
                rvol = v / sma_v if sma_v > 0 else 1.0
                if rvol < 2.0 or rvol > rvol_max: continue
                
                entry_p = mat[i+1, 0]
                if max_entry_ext < 10.0 and (entry_p - ceil)/ceil > max_entry_ext: continue
                
                initial_stop = max(l, entry_p - 1.0 * cur_atr)
                risk = entry_p - initial_stop
                if risk / entry_p > 0.045 or risk / entry_p < 0.012: continue
                
                t1_p = entry_p + 1.5 * risk
                hit_t1 = False
                t1_ret = 0.0
                trade_done = False
                
                for j in range(i+1, min(n, i+45)):
                    bj_o, bj_h, bj_l, bj_c = mat[j, 0], mat[j, 1], mat[j, 2], mat[j, 3]
                    if use_rejection_cut and j == i+1 and bj_c < ceil and j+1 < n:
                        exit_p = mat[j+1, 0]
                        net_pnl = (exit_p - entry_p)/entry_p - friction
                        r_mult = (exit_p - entry_p)/risk
                        trades.append({'symbol': sym, 'sig_date': sig_date, 'entry_date': dates[i+1], 'ceil': ceil, 'entry_p': entry_p, 'stop_loss': initial_stop, 't1': t1_p, 'exit_date': dates[j+1], 'exit_p': exit_p, 'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0, 'reason': 'Day 2 Cut', 'is_oos': dates[i+1] >= split_date, 'rvol': rvol})
                        trade_done = True
                        break
                        
                    if not hit_t1:
                        if bj_l <= initial_stop:
                            exit_p = min(bj_o, initial_stop)
                            net_pnl = (exit_p - entry_p)/entry_p - friction
                            r_mult = (exit_p - entry_p)/risk
                            trades.append({'symbol': sym, 'sig_date': sig_date, 'entry_date': dates[i+1], 'ceil': ceil, 'entry_p': entry_p, 'stop_loss': initial_stop, 't1': t1_p, 'exit_date': dates[j], 'exit_p': exit_p, 'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0, 'reason': 'Stop Loss Hit', 'is_oos': dates[i+1] >= split_date, 'rvol': rvol})
                            trade_done = True
                            break
                        elif bj_h >= t1_p:
                            hit_t1 = True
                            t1_ret = (t1_p - entry_p)/entry_p - friction
                            initial_stop = entry_p * 1.003
                    else:
                        if bj_l <= initial_stop:
                            net_pnl = 0.333 * t1_ret
                            trades.append({'symbol': sym, 'sig_date': sig_date, 'entry_date': dates[i+1], 'ceil': ceil, 'entry_p': entry_p, 'stop_loss': initial_stop, 't1': t1_p, 'exit_date': dates[j], 'exit_p': initial_stop, 'pnl': net_pnl, 'r': 0.5, 'win': True, 'reason': 'Breakeven Trailed', 'is_oos': dates[i+1] >= split_date, 'rvol': rvol})
                            trade_done = True
                            break
                        if bj_c < ema20[j] and j+1 < n:
                            exit_p2 = mat[j+1, 0]
                            t2_ret = (exit_p2 - entry_p)/entry_p - friction
                            net_pnl = 0.333 * t1_ret + 0.667 * t2_ret
                            r_mult = 0.333 * 1.5 + 0.667 * (exit_p2 - entry_p)/risk
                            trades.append({'symbol': sym, 'sig_date': sig_date, 'entry_date': dates[i+1], 'ceil': ceil, 'entry_p': entry_p, 'stop_loss': initial_stop, 't1': t1_p, 'exit_date': dates[j+1], 'exit_p': exit_p2, 'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0, 'reason': '20 EMA Trailing Exit', 'is_oos': dates[i+1] >= split_date, 'rvol': rvol})
                            trade_done = True
                            break
                if not trade_done:
                    last_p = mat[min(n-1, i+44), 3]
                    net_pnl = (last_p - entry_p)/entry_p - friction if not hit_t1 else 0.333 * t1_ret + 0.667 * ((last_p - entry_p)/entry_p - friction)
                    trades.append({'symbol': sym, 'sig_date': sig_date, 'entry_date': dates[i+1], 'ceil': ceil, 'entry_p': entry_p, 'stop_loss': initial_stop, 't1': t1_p, 'exit_date': dates[min(n-1, i+44)], 'exit_p': last_p, 'pnl': net_pnl, 'r': net_pnl / (risk/entry_p), 'win': net_pnl > 0, 'reason': 'Time Exit', 'is_oos': dates[i+1] >= split_date, 'rvol': rvol})

        df_t = pd.DataFrame(trades).drop_duplicates(subset=['entry_date', 'symbol'])
        tr = df_t[~df_t['is_oos']]
        oo = df_t[df_t['is_oos']]
        
        def s_line(name, s):
            nt = len(s)
            w = s[s['win']]
            l = s[~s['win']]
            wr = len(w)/nt*100 if nt>0 else 0
            pf = w['pnl'].sum() / abs(l['pnl'].sum()) if len(l)>0 else 99
            avg_w = w['pnl'].mean()*100 if len(w)>0 else 0
            avg_l = l['pnl'].mean()*100 if len(l)>0 else 0
            payoff = abs(avg_w/avg_l) if abs(avg_l)>0 else 0
            mean_r = s['r'].mean() if nt>0 else 0
            return f"Trades: {nt:3d} | WR: {wr:4.1f}% | Avg Win: +{avg_w:4.2f}% | Avg Loss: {avg_l:4.2f}% | Payoff: {payoff:4.2f} | PF: {pf:4.2f} | E(R): {mean_r:+.3f}R"
            
        print(f"\n=== {variant_name.upper()} ===")
        print(f"  Train (2023-2025): {s_line('Train', tr)}")
        print(f"  OOS   (2025-2026): {s_line('OOS  ', oo)}")
        print(f"  Full 3-Year      : {s_line('Full ', df_t)}")
        
        # Save V2 calls to file
        if 'Calibrated Anti-Exhaustion (RVOL 2-4.5x' in variant_name:
            df_t.to_json('data/calibrated_anti_exhaustion_calls.json', orient='records', indent=2)

if __name__ == '__main__':
    compare_anti_exhaustion_variants()
