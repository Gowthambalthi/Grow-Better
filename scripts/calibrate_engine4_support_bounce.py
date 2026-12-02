import os
import json
import math
import numpy as np
import pandas as pd

def calculate_wilson_ci(wins, total, confidence=0.95):
    if total == 0:
        return 0.0, 0.0, 0.0
    z = 1.95996
    p_hat = wins / total
    denom = 1 + (z**2) / total
    center = (p_hat + (z**2) / (2 * total)) / denom
    margin = (z * math.sqrt((p_hat * (1 - p_hat) / total) + ((z**2) / (4 * (total**2))))) / denom
    return p_hat, max(0.0, center - margin), min(1.0, center + margin)

def run_calibration():
    print("Calibrating Institutional Support Bounce (Engine 4)...", flush=True)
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
            
            # 200 EMA & 50 EMA
            alpha200 = 2.0 / 201
            ema200 = np.zeros(n)
            ema200[0] = c[0]
            for t in range(1, n):
                ema200[t] = alpha200 * c[t] + (1 - alpha200) * ema200[t-1]
                
            alpha50 = 2.0 / 51
            ema50 = np.zeros(n)
            ema50[0] = c[0]
            for t in range(1, n):
                ema50[t] = alpha50 * c[t] + (1 - alpha50) * ema50[t-1]
                
            stock_data[sym] = {'dates': dates, 'mat': mat, 'v_sma': v_sma, 'atr': atr, 'ema200': ema200, 'ema50': ema50}
        except:
            continue
            
    print(f"Loaded {len(stock_data)} stocks.", flush=True)
    split_date = '2025-09-16'
    
    # We test 3 variations:
    # 1. Double Bottom at Key Demand Floor (W-Pattern, like TCS) with scale-out at +3.5%
    # 2. Channel Floor Support Bounce (Multi-touch, like TATATECH)
    # 3. Combined Engine 4 Institutional Setup
    
    variations = [
        {'name': 'V1_Double_Bottom_TCS_Style', 'w_only': True, 'multi_only': False, 'min_vol': 1.1, 't1': 0.035, 'stop_atr': 0.4},
        {'name': 'V2_Channel_Floor_TATATECH_Style', 'w_only': False, 'multi_only': True, 'min_vol': 1.0, 't1': 0.035, 'stop_atr': 0.5},
        {'name': 'V3_Combined_Institutional_Engine4', 'w_only': False, 'multi_only': False, 'min_vol': 1.1, 't1': 0.035, 'stop_atr': 0.45},
    ]
    
    for var in variations:
        trades = []
        for sym, d in stock_data.items():
            mat = d['mat']
            dates = d['dates']
            v_sma = d['v_sma']
            atr = d['atr']
            ema200 = d['ema200']
            ema50 = d['ema50']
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
                if c <= o or h == l: # Green candle required
                    continue
                if c < ema200[i]: # Trend filter: above rising/flat 200 EMA
                    continue
                if v < var['min_vol'] * sma_v: # Volume surge on bounce
                    continue
                    
                rng = h - l
                lower_wick = (min(o, c) - l) / rng
                close_pos = (c - l) / rng
                
                # Candlestick quality: hammer or strong upper 30% close
                if lower_wick < 0.30 and close_pos < 0.65:
                    continue
                    
                # Support Floor check:
                # Search window [i-60 : i-12]
                sub_l = mat[max(0, i-60) : i-12, 2]
                min_idx = np.argmin(sub_l)
                b1_low = sub_l[min_idx]
                actual_b1_idx = max(0, i-60) + min_idx
                
                # Check previous bounce magnitude
                mid_peak = np.max(mat[actual_b1_idx : i, 1])
                if mid_peak < b1_low * 1.08: # Prior bounce was at least 8%
                    continue
                    
                # Retest of floor
                if abs(l - b1_low) / b1_low > 0.02 or c < b1_low:
                    continue
                # Don't buy if already extended >2.5% from floor
                if (c - b1_low) / b1_low > 0.025:
                    continue
                    
                # Multi-touch vs W check
                window_lows = mat[max(0, i-60) : i-5, 2]
                touches = np.sum((window_lows <= b1_low * 1.025))
                
                if var['w_only'] and touches != 2:
                    continue
                if var['multi_only'] and touches < 3:
                    continue
                    
                # Stop loss below floor
                stop_loss = b1_low - var['stop_atr'] * cur_atr
                risk_pct = (c - stop_loss) / c
                if risk_pct > 0.045 or risk_pct < 0.012:
                    continue
                if (mid_peak - c) / c < 1.6 * risk_pct:
                    continue
                    
                # Next day execution
                entry_date = dates[i+1]
                entry_p = mat[i+1, 0]
                stop_p = stop_loss
                t1_p = entry_p * (1.0 + var['t1'])
                runner_ceiling = min(mid_peak, entry_p * 1.15)
                
                hit_t1 = False
                t1_ret = 0.0
                for j in range(i+1, min(n, i+22)):
                    bj_h, bj_l, bj_o, bj_c = mat[j, 1], mat[j, 2], mat[j, 0], mat[j, 3]
                    
                    if not hit_t1:
                        if bj_l <= stop_p:
                            pnl = (min(bj_o, stop_p) - entry_p) / entry_p - 0.0028
                            trades.append({'date': entry_date, 'pnl': pnl, 'win': pnl > 0, 'reason': 'Stop Loss', 'is_oos': entry_date >= split_date})
                            last_trade = j
                            break
                        elif bj_h >= t1_p:
                            hit_t1 = True
                            t1_ret = (t1_p - entry_p) / entry_p - 0.0028
                            stop_p = entry_p * 1.0028
                    else:
                        if bj_h >= runner_ceiling:
                            t2_ret = (runner_ceiling - entry_p) / entry_p - 0.0028
                            pnl = 0.5 * t1_ret + 0.5 * t2_ret
                            trades.append({'date': entry_date, 'pnl': pnl, 'win': True, 'reason': 'Ceiling Hit', 'is_oos': entry_date >= split_date})
                            last_trade = j
                            break
                        elif bj_l <= stop_p:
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
        print(f"\n=======================================================", flush=True)
        print(f"      VARIATION: {var['name']} (Total Trades: {len(tdf)})", flush=True)
        print(f"=======================================================", flush=True)
        if len(tdf) == 0:
            continue
            
        for sub_name, sub in [("ALL 3 YEARS (2023-2026)", tdf), 
                              ("IN-SAMPLE (2023-Sep 2025)", tdf[~tdf['is_oos']]), 
                              ("OUT-OF-SAMPLE (Sep 2025-2026)", tdf[tdf['is_oos']])]:
            nt = len(sub)
            if nt == 0:
                continue
            wins = sub[sub['win']]
            losses = sub[~sub['win']]
            wr, ci_l, ci_h = calculate_wilson_ci(len(wins), nt)
            tot_w = wins['pnl'].sum()
            tot_l = abs(losses['pnl'].sum()) if len(losses) > 0 else 1e-4
            pf = tot_w / tot_l
            print(f"\n[{sub_name}]")
            print(f"  Trades:        {nt} ({nt/3.0:.1f} trades/yr | {nt/(3.0*52):.1f} calls/wk)")
            print(f"  Win Rate:      {wr*100:.2f}% (95% Wilson CI: [{ci_l*100:.1f}%, {ci_h*100:.1f}%])")
            print(f"  Profit Factor: {pf:.2f}")
            print(f"  Avg Win:       +{wins['pnl'].mean()*100:.2f}% | Avg Loss: {losses['pnl'].mean()*100:.2f}%")
            print(f"  Expectancy:    +{sub['pnl'].mean()*100:.2f}% per trade")
            print(f"  Exit Breakdown:")
            for r, c in sub['reason'].value_counts().items():
                print(f"    - {r}: {c} ({c/nt*100:.1f}%)")

if __name__ == '__main__':
    run_calibration()
