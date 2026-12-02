import os
import json
import numpy as np
import pandas as pd

def test_stop_distances():
    with open('data/universe_filtered.json') as f:
        u = json.load(f)
    symbols = [s['symbol'] for s in u['stocks']]
    
    stock_data = {}
    for sym in symbols[:400]:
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
            v = mat[:, 4]
            c = mat[:, 3]
            h = mat[:, 1]
            l = mat[:, 2]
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
            
    # Test stops:
    # 1. Tight 1.2% below floor
    # 2. 0.8 ATR below floor
    # 3. Low of confirmation bar - 0.5 ATR
    # 4. Low of confirmation bar (just below wick)
    
    for stop_type in ['tight_1.2pct', '0.8_atr_below_floor', 'reversal_wick_minus_0.5atr']:
        wins = 0
        losses = 0
        tot_pnl = []
        for sym, d in stock_data.items():
            mat = d['mat']
            v_sma = d['v_sma']
            atr = d['atr']
            ema200 = d['ema200']
            n = len(d['dates'])
            
            for i in range(70, n - 22):
                o, h, l, c, v = mat[i, 0], mat[i, 1], mat[i, 2], mat[i, 3], mat[i, 4]
                if c <= o or h == l or np.isnan(atr[i]):
                    continue
                if c < ema200[i]:
                    continue
                    
                sub_l = mat[max(0, i-60) : i-12, 2]
                min_idx = np.argmin(sub_l)
                b1_low = sub_l[min_idx]
                actual_b1_idx = max(0, i-60) + min_idx
                mid_peak = np.max(mat[actual_b1_idx : i, 1])
                if mid_peak < b1_low * 1.07:
                    continue
                if abs(l - b1_low)/b1_low > 0.02 or c < b1_low:
                    continue
                if (c - b1_low)/b1_low > 0.025:
                    continue
                    
                lower_wick = (min(o, c) - l) / (h - l)
                close_pos = (c - l) / (h - l)
                if lower_wick < 0.30 and close_pos < 0.65:
                    continue
                    
                entry_p = mat[i+1, 0]
                
                if stop_type == 'tight_1.2pct':
                    stop_p = b1_low * 0.988
                elif stop_type == '0.8_atr_below_floor':
                    stop_p = b1_low - 0.8 * atr[i]
                elif stop_type == 'reversal_wick_minus_0.5atr':
                    stop_p = min(b1_low, l) - 0.5 * atr[i]
                    
                target_p = min(mid_peak, entry_p * 1.10)
                
                # Check outcome over next 15 days
                stopped = False
                for j in range(i+1, min(n, i+16)):
                    if mat[j, 2] <= stop_p:
                        stopped = True
                        pnl = (min(mat[j, 0], stop_p) - entry_p) / entry_p - 0.0028
                        tot_pnl.append(pnl)
                        losses += 1
                        break
                    elif mat[j, 1] >= target_p:
                        pnl = (target_p - entry_p) / entry_p - 0.0028
                        tot_pnl.append(pnl)
                        wins += 1
                        break
                else:
                    last_c = mat[min(n-1, i+15), 3]
                    pnl = (last_c - entry_p) / entry_p - 0.0028
                    tot_pnl.append(pnl)
                    if pnl > 0:
                        wins += 1
                    else:
                        losses += 1
                        
        tot = wins + losses
        if tot > 0:
            print(f"Stop Type: {stop_type:30} | Total: {tot} | Win Rate: {wins/tot*100:.2f}% | Avg PnL: {np.mean(tot_pnl)*100:.2f}% | Sum PnL: {np.sum(tot_pnl)*100:.1f}%")

if __name__ == '__main__':
    test_stop_distances()
