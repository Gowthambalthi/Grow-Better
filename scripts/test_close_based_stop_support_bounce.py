import os
import json
import numpy as np
import pandas as pd

def test_close_based_stops():
    print("Testing Daily Close < Support Floor vs Intraday Wick Stop...", flush=True)
    with open('data/universe_filtered.json') as f:
        u = json.load(f)
    symbols = [s['symbol'] for s in u['stocks']]
    
    stock_data = {}
    for sym in symbols:
        p = f'data/ohlcv_3y/{sym}.json'
        if not os.path.exists(p):
            continue
        try:
            with open(p) as f:
                d = json.load(f)
            candles = d.get('candles', [])
            if len(candles) < 220:
                continue
            arr = []
            dates = []
            for c in candles:
                dates.append(c[0])
                arr.append([c[1], c[2], c[3], c[4], c[5]])
            mat = np.array(arr, dtype=np.float64)
            c = mat[:, 3]
            o = mat[:, 0]
            h = mat[:, 1]
            l = mat[:, 2]
            v = mat[:, 4]
            n = len(c)
            
            v_sma = np.convolve(v, np.ones(20)/20, mode='valid')
            v_sma = np.pad(v_sma, (19, 0), constant_values=np.nan)
            
            tr = np.zeros(n)
            tr[0] = h[0] - l[0]
            tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
            atr = np.convolve(tr, np.ones(14)/14, mode='valid')
            atr = np.pad(atr, (13, 0), constant_values=np.nan)
            
            alpha200 = 2.0 / 201
            ema200 = np.zeros(n)
            ema200[0] = c[0]
            for t in range(1, n):
                ema200[t] = alpha200 * c[t] + (1 - alpha200) * ema200[t-1]
                
            stock_data[sym] = {'dates': dates, 'mat': mat, 'v_sma': v_sma, 'atr': atr, 'ema200': ema200}
        except:
            continue
            
    split_date = '2025-09-16'
    
    for stop_mode in ['Intraday_Wick_Touch', 'Daily_Close_Below_Floor']:
        trades = []
        for sym, d in stock_data.items():
            mat = d['mat']
            dates = d['dates']
            v_sma = d['v_sma']
            atr = d['atr']
            ema200 = d['ema200']
            n = len(dates)
            
            last_trade = -99
            for i in range(75, n - 22):
                if i <= last_trade + 10:
                    continue
                o, h, l, c, v = mat[i, 0], mat[i, 1], mat[i, 2], mat[i, 3], mat[i, 4]
                sma_v = v_sma[i]
                cur_atr = atr[i]
                
                if np.isnan(sma_v) or sma_v < 15000 or np.isnan(cur_atr):
                    continue
                if c <= o or h == l:
                    continue
                if c < ema200[i]:
                    continue
                if v < 1.0 * sma_v:
                    continue
                    
                rng = h - l
                lower_wick = (min(o, c) - l) / rng
                close_pos = (c - l) / rng
                if lower_wick < 0.25 and close_pos < 0.60:
                    continue
                    
                sub_l = mat[max(0, i-60) : i-12, 2]
                min_idx = np.argmin(sub_l)
                b1_low = sub_l[min_idx]
                actual_b1_idx = max(0, i-60) + min_idx
                mid_peak = np.max(mat[actual_b1_idx : i, 1])
                if mid_peak < b1_low * 1.07:
                    continue
                if abs(l - b1_low) / b1_low > 0.02 or c < b1_low:
                    continue
                if (c - b1_low) / b1_low > 0.025:
                    continue
                    
                entry_date = dates[i+1]
                entry_p = mat[i+1, 0]
                floor_stop = b1_low * 0.99
                t1_p = entry_p * 1.035
                runner_ceiling = min(mid_peak, entry_p * 1.12)
                
                hit_t1 = False
                t1_ret = 0.0
                
                for j in range(i+1, min(n, i+22)):
                    bj_h, bj_l, bj_o, bj_c = mat[j, 1], mat[j, 2], mat[j, 0], mat[j, 3]
                    
                    # Check stop condition
                    is_stopped = False
                    exit_price = 0.0
                    if not hit_t1:
                        if stop_mode == 'Intraday_Wick_Touch':
                            if bj_l <= floor_stop:
                                is_stopped = True
                                exit_price = min(bj_o, floor_stop)
                        elif stop_mode == 'Daily_Close_Below_Floor':
                            # Emergency gap / drop protection at -5%
                            if bj_l <= entry_p * 0.95:
                                is_stopped = True
                                exit_price = min(bj_o, entry_p * 0.95)
                            elif bj_c < floor_stop: # Confirmed close below floor
                                is_stopped = True
                                exit_price = bj_c
                                
                        if is_stopped:
                            pnl = (exit_price - entry_p) / entry_p - 0.0028
                            trades.append({'date': entry_date, 'pnl': pnl, 'win': pnl > 0, 'reason': 'Stop Loss', 'is_oos': entry_date >= split_date})
                            last_trade = j
                            break
                        elif bj_h >= t1_p:
                            hit_t1 = True
                            t1_ret = (t1_p - entry_p) / entry_p - 0.0028
                    else:
                        if bj_h >= runner_ceiling:
                            t2_ret = (runner_ceiling - entry_p) / entry_p - 0.0028
                            pnl = 0.5 * t1_ret + 0.5 * t2_ret
                            trades.append({'date': entry_date, 'pnl': pnl, 'win': True, 'reason': 'Ceiling Hit', 'is_oos': entry_date >= split_date})
                            last_trade = j
                            break
                        elif bj_l <= entry_p * 1.0028: # Breakeven stop on runner
                            pnl = 0.5 * t1_ret
                            trades.append({'date': entry_date, 'pnl': pnl, 'win': True, 'reason': 'BE Trailed', 'is_oos': entry_date >= split_date})
                            last_trade = j
                            break
                else:
                    last_c = mat[min(n-1, i+21), 3]
                    if not hit_t1:
                        pnl = (last_c - entry_p) / entry_p - 0.0028
                    else:
                        t2_ret = (last_c - entry_p) / entry_p - 0.0028
                        pnl = 0.5 * t1_ret + 0.5 * t2_ret
                    trades.append({'date': entry_date, 'pnl': pnl, 'win': pnl > 0, 'reason': 'Time Exit', 'is_oos': entry_date >= split_date})
                    last_trade = i + 21

        tdf = pd.DataFrame(trades)
        wins = tdf[tdf['win']]
        losses = tdf[~tdf['win']]
        wr = len(wins) / len(tdf) if len(tdf) > 0 else 0
        tot_w = wins['pnl'].sum()
        tot_l = abs(losses['pnl'].sum()) if len(losses) > 0 else 1e-4
        pf = tot_w / tot_l
        print(f"\n[{stop_mode}]")
        print(f"  Total Trades:  {len(tdf)}")
        print(f"  Win Rate:      {wr*100:.2f}%")
        print(f"  Profit Factor: {pf:.2f}")
        print(f"  Avg Win:       +{wins['pnl'].mean()*100:.2f}% | Avg Loss: {losses['pnl'].mean()*100:.2f}%")
        print(f"  Expectancy:    +{tdf['pnl'].mean()*100:.2f}% per trade")
        print(f"  Exit Breakdown: {dict(tdf['reason'].value_counts())}")

if __name__ == '__main__':
    test_close_based_stops()
