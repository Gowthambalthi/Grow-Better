import os
import json
import math
import numpy as np
import pandas as pd
from v2_rigorous_breakout_research import load_all_data, calculate_wilson_ci, calculate_r_ci, max_drawdown

def run_calibrated_backtest():
    print("Loading 3-year data for Calibrated Anti-Exhaustion Breakout Backtest...", flush=True)
    stock_data, nifty_data = load_all_data()
    
    split_date = '2025-09-16'
    friction = 0.0028 # Zerodha 0.28% round-trip delivery friction
    
    trades = []
    skipped_exhaustion = []
    skipped_chase = []
    
    for sym, d in stock_data.items():
        mat = d['mat']
        dates = d['dates']
        v_sma = d['v_sma']
        atr = d['atr']
        ema20 = d['ema20']
        ema200 = d['ema200']
        cap = d['cap']
        n = len(dates)
        
        # Institutional Gate: Focus on Large Caps (>= 50 Cr daily turnover)
        if cap != 'Large Cap':
            continue
            
        for i in range(50, n - 25):
            sig_date = dates[i]
            
            # Market Gate: NIFTY 50 > 50 EMA
            if nifty_data and sig_date in nifty_data:
                nc, ne50 = nifty_data[sig_date]
                if nc < ne50:
                    continue
                    
            o, h, l, c, v = mat[i, 0], mat[i, 1], mat[i, 2], mat[i, 3], mat[i, 4]
            sma_v = v_sma[i]
            cur_atr = atr[i]
            
            if np.isnan(sma_v) or sma_v < 15000 or np.isnan(cur_atr) or cur_atr <= 0:
                continue
            if c < ema200[i]:
                continue
                
            # Base definition: 40-day consolidation
            base_window = mat[max(0, i-40) : i, :]
            ceil = np.max(base_window[:, 1])
            floor = np.min(base_window[:, 2])
            base_depth = (ceil - floor) / ceil
            
            if not (0.04 <= base_depth <= 0.20):
                continue
            if h < ceil:
                continue
                
            touches = int(np.sum(base_window[:, 1] >= ceil * 0.985))
            if touches < 2:
                continue
                
            # Candle geometry
            rng = max(h - l, 1e-4)
            body = c - o
            body_ratio = body / rng
            close_loc = (c - l) / rng
            upper_wick = (h - max(o, c)) / rng
            is_green = (c > o)
            rvol = v / sma_v if sma_v > 0 else 1.0
            
            # 1. Require clean close above ceiling + 0.2 ATR
            if c < ceil + 0.20 * cur_atr:
                continue
            if not is_green or body_ratio < 0.50 or close_loc < 0.65 or upper_wick > 0.30:
                continue
                
            # -------------------------------------------------------------
            # THE ANTI-EXHAUSTION & ANTI-CHASE RULES
            # -------------------------------------------------------------
            # Rule 1: Volume Sweet Spot (Reject RVOL > 5.0x climax exhaustion, like PTC & GESHIP)
            if rvol > 5.0:
                skipped_exhaustion.append({'symbol': sym, 'date': sig_date, 'rvol': rvol, 'reason': 'RVOL > 5x Climax Exhaustion'})
                continue
            if rvol < 2.0:
                continue
                
            # Rule 2: Anti-Chase Buy Pocket at Day t+1 Open
            entry_p = mat[i+1, 0] # Day t+1 Open
            max_buy_pocket = ceil + 0.6 * cur_atr
            if entry_p > max_buy_pocket or (entry_p - ceil) / ceil > 0.025:
                # Price opened too far above ceiling (like GOODLUCK & SUDARSCHEM)
                skipped_chase.append({'symbol': sym, 'date': sig_date, 'entry_p': entry_p, 'ceil': ceil, 'reason': 'Chasing > 2.5% above ceiling'})
                continue
                
            # Initial Stop Loss: Breakout Candle Low or Entry - 1.0 ATR
            initial_stop = max(l, entry_p - 1.0 * cur_atr)
            risk = entry_p - initial_stop
            if risk / entry_p > 0.045 or risk / entry_p < 0.012:
                continue
                
            # Trade targets
            t1_p = entry_p + 1.5 * risk
            hit_t1 = False
            t1_ret = 0.0
            trade_exited = False
            
            # Trade loop
            for j in range(i+1, min(n, i+45)):
                bj_o, bj_h, bj_l, bj_c = mat[j, 0], mat[j, 1], mat[j, 2], mat[j, 3]
                
                # Rule 3: Immediate Day 2 Rejection Exit (If Day 2 closes below ceiling, cut at Day 3 Open!)
                if j == i + 1: # Day 2 (first holding day)
                    if bj_c < ceil and j + 1 < n:
                        # Rejection confirmed! Exit at Day 3 Open
                        exit_p = mat[j+1, 0]
                        exit_date = dates[j+1]
                        net_pnl = (exit_p - entry_p) / entry_p - friction
                        r_mult = (exit_p - entry_p) / risk
                        trades.append({
                            'symbol': sym, 'signal_date': sig_date, 'entry_date': dates[i+1],
                            'ceil': ceil, 'entry_p': entry_p, 'stop_loss': initial_stop,
                            'target1': t1_p, 'exit_date': exit_date, 'exit_p': exit_p,
                            'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0,
                            'reason': 'Day 2 Rejection Cut', 'rvol': rvol, 'cap': cap,
                            'is_oos': dates[i+1] >= split_date
                        })
                        trade_exited = True
                        break
                        
                if not hit_t1:
                    if bj_l <= initial_stop:
                        exit_p = min(bj_o, initial_stop)
                        exit_date = dates[j]
                        net_pnl = (exit_p - entry_p) / entry_p - friction
                        r_mult = (exit_p - entry_p) / risk
                        trades.append({
                            'symbol': sym, 'signal_date': sig_date, 'entry_date': dates[i+1],
                            'ceil': ceil, 'entry_p': entry_p, 'stop_loss': initial_stop,
                            'target1': t1_p, 'exit_date': exit_date, 'exit_p': exit_p,
                            'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0,
                            'reason': 'Stop Loss Hit', 'rvol': rvol, 'cap': cap,
                            'is_oos': dates[i+1] >= split_date
                        })
                        trade_exited = True
                        break
                    elif bj_h >= t1_p:
                        hit_t1 = True
                        t1_ret = (t1_p - entry_p) / entry_p - friction
                        initial_stop = entry_p * 1.003 # Breakeven + buffer
                else:
                    # Trailing phase
                    if bj_l <= initial_stop:
                        exit_date = dates[j]
                        net_pnl = 0.333 * t1_ret
                        r_mult = 0.333 * 1.5
                        trades.append({
                            'symbol': sym, 'signal_date': sig_date, 'entry_date': dates[i+1],
                            'ceil': ceil, 'entry_p': entry_p, 'stop_loss': initial_stop,
                            'target1': t1_p, 'exit_date': exit_date, 'exit_p': initial_stop,
                            'pnl': net_pnl, 'r': r_mult, 'win': True,
                            'reason': 'Breakeven Trailed', 'rvol': rvol, 'cap': cap,
                            'is_oos': dates[i+1] >= split_date
                        })
                        trade_exited = True
                        break
                    if bj_c < ema20[j] and j + 1 < n:
                        exit_p2 = mat[j+1, 0]
                        exit_date = dates[j+1]
                        t2_ret = (exit_p2 - entry_p) / entry_p - friction
                        net_pnl = 0.333 * t1_ret + 0.667 * t2_ret
                        r_mult = 0.333 * 1.5 + 0.667 * (exit_p2 - entry_p) / risk
                        trades.append({
                            'symbol': sym, 'signal_date': sig_date, 'entry_date': dates[i+1],
                            'ceil': ceil, 'entry_p': entry_p, 'stop_loss': initial_stop,
                            'target1': t1_p, 'exit_date': exit_date, 'exit_p': exit_p2,
                            'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0,
                            'reason': '20 EMA Trailing Exit', 'rvol': rvol, 'cap': cap,
                            'is_oos': dates[i+1] >= split_date
                        })
                        trade_exited = True
                        break
            if not trade_exited:
                last_p = mat[min(n-1, i+44), 3]
                if not hit_t1:
                    net_pnl = (last_p - entry_p) / entry_p - friction
                    r_mult = (last_p - entry_p) / risk
                else:
                    t2_ret = (last_p - entry_p) / entry_p - friction
                    net_pnl = 0.333 * t1_ret + 0.667 * t2_ret
                    r_mult = 0.333 * 1.5 + 0.667 * (last_p - entry_p) / risk
                trades.append({
                    'symbol': sym, 'signal_date': sig_date, 'entry_date': dates[i+1],
                    'ceil': ceil, 'entry_p': entry_p, 'stop_loss': initial_stop,
                    'target1': t1_p, 'exit_date': dates[min(n-1, i+44)], 'exit_p': last_p,
                    'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0,
                    'reason': 'Time Exit (45d)', 'rvol': rvol, 'cap': cap,
                    'is_oos': dates[i+1] >= split_date
                })

    df = pd.DataFrame(trades).drop_duplicates(subset=['entry_date', 'symbol'])
    df.to_json('data/calibrated_v2_trades.json', orient='records', indent=2)
    print(f"Total Calibrated Trades Generated: {len(df)}", flush=True)
    print(f"Skipped Climax Exhaustion Traps (RVOL > 5x): {len(skipped_exhaustion)}")
    print(f"Skipped Overextended Chases (> 2.5% above ceil): {len(skipped_chase)}")
    
    # Evaluate Train vs OOS
    train = df[~df['is_oos']]
    oos = df[df['is_oos']]
    
    def report_period(label, d_sub):
        nt = len(d_sub)
        if nt == 0: return
        w = d_sub[d_sub['win']]
        l = d_sub[~d_sub['win']]
        wr, ci_l, ci_h = calculate_wilson_ci(len(w), nt)
        pf = w['pnl'].sum() / abs(l['pnl'].sum()) if len(l) > 0 else 99.0
        avg_w = w['pnl'].mean() * 100 if len(w) > 0 else 0
        avg_l = l['pnl'].mean() * 100 if len(l) > 0 else 0
        payoff = abs(avg_w / avg_l) if abs(avg_l) > 0 else 0
        mean_r, r_l, r_h = calculate_r_ci(d_sub['r'].tolist())
        calls_per_wk = nt / (2.0 * 52) if 'Train' in label else nt / 52
        severe = d_sub[(d_sub['pnl'] <= -0.05) | (d_sub['r'] <= -1.25)]
        
        print(f"\n================================================================================")
        print(f"  {label.upper()}")
        print(f"================================================================================")
        print(f"  Total Trades:     {nt} ({calls_per_wk:.1f} calls / week)")
        print(f"  Win Rate:         {wr*100:.2f}% (95% Wilson CI: [{ci_l*100:.1f}%, {ci_h*100:.1f}%])")
        print(f"  Profit Factor:    {pf:.2f} (after 0.28% Zerodha friction)")
        print(f"  Average Win:      +{avg_w:.2f}% | Average Loss: {avg_l:.2f}%")
        print(f"  Payoff Ratio:     {payoff:.2f} : 1")
        print(f"  Expectancy E(R):  {mean_r:+.3f}R per trade (95% CI: [{r_l:+.3f}R, {r_h:+.3f}R])")
        print(f"  Severe Trap Rate: {len(severe)} / {nt} ({len(severe)/nt*100:.1f}%)")
        print(f"  Day 2 Cuts:       {len(d_sub[d_sub['reason'] == 'Day 2 Rejection Cut'])} trades")

    report_period("In-Sample Train (Sep 2023 - Sep 2025)", train)
    report_period("Out-of-Sample Holdout (Sep 2025 - Sep 2026)", oos)
    report_period("Full 3-Year Audited System", df)

if __name__ == '__main__':
    run_calibrated_backtest()
