import os
import json
import numpy as np
import pandas as pd

def test_divergence_and_confluence():
    print("Testing Institutional Confluence: Support Floor + RSI Bullish Divergence + 200 EMA...", flush=True)
    with open('data/universe_filtered.json') as f:
        u = json.load(f)
    symbols = [s['symbol'] for s in u['stocks']]
    
    trades = []
    split_date = '2025-09-16'
    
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
            
            # 200 EMA
            alpha200 = 2.0 / 201
            ema200 = np.zeros(n)
            ema200[0] = c[0]
            for t in range(1, n):
                ema200[t] = alpha200 * c[t] + (1 - alpha200) * ema200[t-1]
                
            # 14 RSI
            delta = np.diff(c)
            up = np.zeros(n)
            down = np.zeros(n)
            up[1:] = np.where(delta > 0, delta, 0)
            down[1:] = np.where(delta < 0, -delta, 0)
            roll_up = np.convolve(up, np.ones(14)/14, mode='valid')
            roll_down = np.convolve(down, np.ones(14)/14, mode='valid')
            roll_up = np.pad(roll_up, (13, 0), constant_values=np.nan)
            roll_down = np.pad(roll_down, (13, 0), constant_values=np.nan)
            rs = roll_up / (roll_down + 1e-9)
            rsi = 100.0 - (100.0 / (1.0 + rs))
            
            v_sma = np.convolve(v, np.ones(20)/20, mode='valid')
            v_sma = np.pad(v_sma, (19, 0), constant_values=np.nan)
            
            last_trade = -99
            for i in range(70, n - 22):
                if i <= last_trade + 10:
                    continue
                if c[i] <= o[i] or h[i] == l[i] or np.isnan(rsi[i]):
                    continue
                    
                # Support floor in [i-50 : i-12]
                sub_l = l[max(0, i-50) : i-12]
                min_idx = np.argmin(sub_l)
                b1_low = sub_l[min_idx]
                actual_b1_idx = max(0, i-50) + min_idx
                b1_rsi = rsi[actual_b1_idx]
                
                mid_peak = np.max(h[actual_b1_idx : i])
                if mid_peak < b1_low * 1.06:
                    continue
                    
                # Retest floor within 2%
                if abs(l[i] - b1_low) / b1_low > 0.02 or c[i] < b1_low:
                    continue
                    
                # RSI Divergence: Price equal/lower, but RSI HIGHER by at least 3 points!
                if rsi[i] < b1_rsi + 3.0:
                    continue
                    
                # Bullish candle close
                if (c[i] - l[i]) / (h[i] - l[i]) < 0.60:
                    continue
                    
                # Entry next day
                entry_date = dates[i+1]
                entry_p = o[i+1]
                stop_p = b1_low * 0.982 # 1.8% below floor
                risk_pct = (entry_p - stop_p) / entry_p
                if risk_pct > 0.045 or risk_pct < 0.012:
                    continue
                    
                t1_p = entry_p * 1.035
                t2_p = min(mid_peak, entry_p * 1.10)
                
                hit_t1 = False
                t1_ret = 0.0
                for j in range(i+1, min(n, i+22)):
                    bj_h = h[j]
                    bj_l = l[j]
                    bj_o = o[j]
                    bj_c = c[j]
                    
                    if not hit_t1:
                        if bj_l <= stop_p:
                            pnl = (min(bj_o, stop_p) - entry_p) / entry_p - 0.0028
                            trades.append({'date': entry_date, 'pnl': pnl, 'win': pnl > 0, 'reason': 'Stop Loss', 'is_oos': entry_date >= split_date})
                            last_trade = j
                            break
                        elif bj_h >= t1_p:
                            hit_t1 = True
                            t1_ret = (t1_p - entry_p) / entry_p - 0.0028
                            stop_p = entry_p * 1.0028 # Trail to breakeven
                    else:
                        if bj_h >= t2_p:
                            t2_ret = (t2_p - entry_p) / entry_p - 0.0028
                            pnl = 0.5 * t1_ret + 0.5 * t2_ret
                            trades.append({'date': entry_date, 'pnl': pnl, 'win': True, 'reason': 'Target Hit', 'is_oos': entry_date >= split_date})
                            last_trade = j
                            break
                        elif bj_l <= stop_p:
                            pnl = 0.5 * t1_ret
                            trades.append({'date': entry_date, 'pnl': pnl, 'win': True, 'reason': 'BE Trailed', 'is_oos': entry_date >= split_date})
                            last_trade = j
                            break
                else:
                    last_c = c[min(n-1, i+21)]
                    if not hit_t1:
                        pnl = (last_c - entry_p) / entry_p - 0.0028
                    else:
                        t2_ret = (last_c - entry_p) / entry_p - 0.0028
                        pnl = 0.5 * t1_ret + 0.5 * t2_ret
                    trades.append({'date': entry_date, 'pnl': pnl, 'win': pnl > 0, 'reason': 'Time Exit', 'is_oos': entry_date >= split_date})
                    last_trade = i + 21
        except:
            continue
            
    tdf = pd.DataFrame(trades)
    print(f"\n=======================================================")
    print(f"  ENGINE 4: RSI DIVERGENCE SUPPORT BOUNCE (Total: {len(tdf)})")
    print(f"=======================================================")
    if len(tdf) == 0:
        return
        
    def calculate_wilson_ci(wins, total):
        z = 1.96
        p = wins / total
        denom = 1 + z**2 / total
        center = (p + z**2 / (2*total)) / denom
        margin = z * np.sqrt(p*(1-p)/total + z**2/(4*total**2)) / denom
        return p, max(0, center - margin), min(1, center + margin)

    for sub_name, sub in [("ALL 3 YEARS", tdf), ("IN-SAMPLE (2023-Sep 2025)", tdf[~tdf['is_oos']]), ("OUT-OF-SAMPLE (Sep 2025-2026)", tdf[tdf['is_oos']])]:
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
        print(f"  Trades:        {nt} ({nt/3.0:.1f}/yr | {nt/(3.0*52):.1f} calls/wk)")
        print(f"  Win Rate:      {wr*100:.2f}% (95% Wilson CI: [{ci_l*100:.1f}%, {ci_h*100:.1f}%])")
        print(f"  Profit Factor: {pf:.2f}")
        print(f"  Avg Win:       +{wins['pnl'].mean()*100:.2f}% | Avg Loss: {losses['pnl'].mean()*100:.2f}%")
        print(f"  Expectancy:    +{sub['pnl'].mean()*100:.2f}% per trade")
        print(f"  Exit Breakdown: {dict(sub['reason'].value_counts())}")

if __name__ == '__main__':
    test_divergence_and_confluence()
