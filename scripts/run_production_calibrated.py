import os
import json
import numpy as np
import pandas as pd
from v2_rigorous_breakout_research import load_all_data, calculate_wilson_ci, calculate_r_ci

def run_production_calibrated_backtest():
    stock_data, nifty_data = load_all_data()
    split_date = '2025-09-16'
    friction = 0.0028
    
    trades = []
    
    for sym, d in stock_data.items():
        if d['cap'] != 'Large Cap': 
            continue
        mat, dates, v_sma, atr, ema20, ema200 = d['mat'], d['dates'], d['v_sma'], d['atr'], d['ema20'], d['ema200']
        n = len(dates)
        
        for i in range(50, n - 25):
            sig_date = dates[i]
            if nifty_data and sig_date in nifty_data:
                if nifty_data[sig_date][0] < nifty_data[sig_date][1]: 
                    continue
                
            o, h, l, c, v = mat[i, 0], mat[i, 1], mat[i, 2], mat[i, 3], mat[i, 4]
            sma_v, cur_atr = v_sma[i], atr[i]
            if np.isnan(sma_v) or sma_v < 15000 or np.isnan(cur_atr) or cur_atr <= 0: 
                continue
            if c < ema200[i]: 
                continue
            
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
            
            rng = max(h - l, 1e-4)
            body = c - o
            if (c - o) <= 0 or (c - l)/rng < 0.65 or body/rng < 0.50: 
                continue
            if c < ceil + 0.20 * cur_atr: 
                continue
            
            rvol = v / sma_v if sma_v > 0 else 1.0
            # CALIBRATED RULE 1: Volume Sweet Spot (2.0x to 6.0x - rejects >6x blow-off traps like PTC/GESHIP)
            if rvol < 2.0 or rvol > 6.0: 
                continue
            
            entry_p = mat[i+1, 0]
            # CALIBRATED RULE 2: Anti-Chase Pocket (Entry <= Ceil + 2.0% - rejects chasing like GOODLUCK)
            if (entry_p - ceil) / ceil > 0.020: 
                continue
            
            initial_stop = max(l, entry_p - 1.0 * cur_atr)
            risk = entry_p - initial_stop
            if risk / entry_p > 0.045 or risk / entry_p < 0.012: 
                continue
            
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
                        trades.append({
                            'symbol': sym, 'sig_date': sig_date, 'entry_date': dates[i+1],
                            'ceil': ceil, 'entry_p': entry_p, 'stop_loss': initial_stop,
                            'risk_pct': (risk/entry_p)*100, 't1': t1_p, 'exit_date': dates[j],
                            'exit_p': exit_p, 'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0,
                            'reason': 'Stop Loss Hit', 'is_oos': dates[i+1] >= split_date, 'rvol': rvol
                        })
                        trade_done = True
                        break
                    elif bj_h >= t1_p:
                        hit_t1 = True
                        t1_ret = (t1_p - entry_p)/entry_p - friction
                        initial_stop = entry_p * 1.003
                else:
                    if bj_l <= initial_stop:
                        net_pnl = 0.333 * t1_ret
                        trades.append({
                            'symbol': sym, 'sig_date': sig_date, 'entry_date': dates[i+1],
                            'ceil': ceil, 'entry_p': entry_p, 'stop_loss': initial_stop,
                            'risk_pct': (risk/entry_p)*100, 't1': t1_p, 'exit_date': dates[j],
                            'exit_p': initial_stop, 'pnl': net_pnl, 'r': 0.5, 'win': True,
                            'reason': 'Breakeven Trailed', 'is_oos': dates[i+1] >= split_date, 'rvol': rvol
                        })
                        trade_done = True
                        break
                    if bj_c < ema20[j] and j+1 < n:
                        exit_p2 = mat[j+1, 0]
                        t2_ret = (exit_p2 - entry_p)/entry_p - friction
                        net_pnl = 0.333 * t1_ret + 0.667 * t2_ret
                        r_mult = 0.333 * 1.5 + 0.667 * (exit_p2 - entry_p)/risk
                        trades.append({
                            'symbol': sym, 'sig_date': sig_date, 'entry_date': dates[i+1],
                            'ceil': ceil, 'entry_p': entry_p, 'stop_loss': initial_stop,
                            'risk_pct': (risk/entry_p)*100, 't1': t1_p, 'exit_date': dates[j+1],
                            'exit_p': exit_p2, 'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0,
                            'reason': '20 EMA Trailing Exit', 'is_oos': dates[i+1] >= split_date, 'rvol': rvol
                        })
                        trade_done = True
                        break
            if not trade_done:
                last_p = mat[min(n-1, i+44), 3]
                net_pnl = (last_p - entry_p)/entry_p - friction if not hit_t1 else 0.333 * t1_ret + 0.667 * ((last_p - entry_p)/entry_p - friction)
                trades.append({
                    'symbol': sym, 'sig_date': sig_date, 'entry_date': dates[i+1],
                    'ceil': ceil, 'entry_p': entry_p, 'stop_loss': initial_stop,
                    'risk_pct': (risk/entry_p)*100, 't1': t1_p, 'exit_date': dates[min(n-1, i+44)],
                    'exit_p': last_p, 'pnl': net_pnl, 'r': net_pnl / (risk/entry_p), 'win': net_pnl > 0,
                    'reason': 'Time Exit', 'is_oos': dates[i+1] >= split_date, 'rvol': rvol
                })

    df = pd.DataFrame(trades).drop_duplicates(subset=['entry_date', 'symbol'])
    df.to_json('data/final_production_calibrated_trades.json', orient='records', indent=2)
    
    print("\n================================================================================")
    print("      CALIBRATED ENGINE 1 (ANTI-EXHAUSTION + LARGE CAP + ASYMMETRIC RUNNER)     ")
    print("================================================================================")
    
    for label, sub in [("In-Sample Train (2023 - 2025)", df[~df['is_oos']]),
                       ("Out-of-Sample Holdout (2025 - 2026)", df[df['is_oos']]),
                       ("Full 3-Year Audited System", df)]:
        nt = len(sub)
        w = sub[sub['win']]
        l = sub[~sub['win']]
        wr, ci_l, ci_h = calculate_wilson_ci(len(w), nt)
        pf = w['pnl'].sum() / abs(l['pnl'].sum()) if len(l)>0 else 99
        avg_w = w['pnl'].mean()*100 if len(w)>0 else 0
        avg_l = l['pnl'].mean()*100 if len(l)>0 else 0
        payoff = abs(avg_w/avg_l) if abs(avg_l)>0 else 0
        mean_r, r_l, r_h = calculate_r_ci(sub['r'].tolist())
        calls_per_wk = nt / (2.0 * 52) if 'Train' in label else (nt / 52 if 'Holdout' in label else nt / 156)
        severe = sub[(sub['pnl'] <= -0.05) | (sub['r'] <= -1.25)]
        
        print(f"\n[{label.upper()}]")
        print(f"  Total Trades:     {nt} ({calls_per_wk:.1f} calls / week)")
        print(f"  Win Rate:         {wr*100:.2f}% (95% Wilson CI: [{ci_l*100:.1f}%, {ci_h*100:.1f}%])")
        print(f"  Profit Factor:    {pf:.2f} (after 0.28% Zerodha friction)")
        print(f"  Average Win:      +{avg_w:.2f}% | Average Loss: {avg_l:.2f}%")
        print(f"  Payoff Ratio:     {payoff:.2f} : 1")
        print(f"  Expectancy E(R):  {mean_r:+.3f}R per trade (95% CI: [{r_l:+.3f}R, {r_h:+.3f}R])")
        print(f"  Severe Trap Rate: {len(severe)} / {nt} ({len(severe)/nt*100:.1f}%)")

    # Now let's extract recent 2026 calls
    print("\n================================================================================")
    print("                     RECENT 2026 OUT-OF-SAMPLE CALLS                            ")
    print("================================================================================")
    oos_trades = df[df['is_oos']].sort_values('entry_date', ascending=False)
    for idx, r in oos_trades.head(12).iterrows():
        status = 'WIN' if r['win'] else 'LOSS'
        print(f"[{status}] {r['symbol']:<12} | Breakout: {r['sig_date']} | Entry: {r['entry_date']} @ Rs {r['entry_p']:.2f} (Ceil: Rs {r['ceil']:.2f}) | Stop: Rs {r['stop_loss']:.2f} (-{r['risk_pct']:.2f}%) | Target1: Rs {r['t1']:.2f} | Exit: {r['exit_date']} @ Rs {r['exit_p']:.2f} | PnL: {r['pnl']*100:+.2f}% ({r['r']:+.2f}R) | RVOL: {r['rvol']:.1f}x | {r['reason']}")

if __name__ == '__main__':
    run_production_calibrated_backtest()
