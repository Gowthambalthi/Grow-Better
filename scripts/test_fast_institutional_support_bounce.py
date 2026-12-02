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

def run_fast_support_bounce():
    print("Loading 3-year OHLCV data...", flush=True)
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
            if len(candles) < 200:
                continue
            # date, open, high, low, close, volume
            arr = []
            dates = []
            for c in candles:
                dates.append(c[0])
                arr.append([c[1], c[2], c[3], c[4], c[5]])
            mat = np.array(arr, dtype=np.float64) # O, H, L, C, V
            # Calculate ATR14 and SMA20(V)
            v = mat[:, 4]
            c = mat[:, 3]
            h = mat[:, 1]
            l = mat[:, 2]
            n = len(c)
            # Vol SMA20
            v_sma = np.convolve(v, np.ones(20)/20, mode='valid')
            v_sma = np.pad(v_sma, (19, 0), constant_values=np.nan)
            # ATR14
            tr = np.zeros(n)
            tr[0] = h[0] - l[0]
            tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
            atr = np.convolve(tr, np.ones(14)/14, mode='valid')
            atr = np.pad(atr, (13, 0), constant_values=np.nan)
            
            # 200 EMA
            alpha = 2.0 / (200 + 1)
            ema200 = np.zeros(n)
            ema200[0] = c[0]
            for t in range(1, n):
                ema200[t] = alpha * c[t] + (1 - alpha) * ema200[t-1]
                
            stock_data[sym] = {
                'dates': dates,
                'mat': mat,
                'v_sma': v_sma,
                'atr': atr,
                'ema200': ema200
            }
        except:
            continue
            
    print(f"Loaded {len(stock_data)} stocks into numpy arrays.", flush=True)
    split_date = '2025-09-16'
    
    # Let's test the 2 Institutional Setups:
    # Setup 1: Double Bottom W-Pattern (like TCS): Retest of prior low formed 15-60 days ago
    # Setup 2: Wyckoff Spring / Liquidity Sweep Reclaim: Sweeps 30-day low and reclaims with hammer
    
    for setup_type in ['Double_Bottom_W', 'Wyckoff_Spring_Reclaim']:
        trades = []
        for sym, d in stock_data.items():
            mat = d['mat']
            dates = d['dates']
            v_sma = d['v_sma']
            atr = d['atr']
            ema200 = d['ema200']
            n = len(dates)
            
            last_trade = -99
            for i in range(70, n - 22):
                if i <= last_trade + 10:
                    continue
                o = mat[i, 0]
                h = mat[i, 1]
                l = mat[i, 2]
                c = mat[i, 3]
                v = mat[i, 4]
                sma_v = v_sma[i]
                cur_atr = atr[i]
                
                if np.isnan(sma_v) or sma_v < 10000 or np.isnan(cur_atr):
                    continue
                if c <= o or h == l:
                    continue
                    
                rng = h - l
                lower_wick = (min(o, c) - l) / rng
                close_pos = (c - l) / rng
                
                valid = False
                floor_p = 0.0
                ceiling_p = 0.0
                
                if setup_type == 'Double_Bottom_W':
                    # Search prior low in [i-60 : i-12]
                    sub_l = mat[max(0, i-60) : i-12, 2]
                    min_idx = np.argmin(sub_l)
                    b1_low = sub_l[min_idx]
                    actual_b1_idx = max(0, i-60) + min_idx
                    # Ceiling is peak between b1 and now
                    mid_highs = mat[actual_b1_idx : i, 1]
                    mid_peak = np.max(mid_highs)
                    
                    if mid_peak >= b1_low * 1.07: # Valid W-neckline
                        # Retest tolerance: low within 2.5% of b1_low and close >= b1_low
                        if abs(l - b1_low) / b1_low <= 0.025 and c >= b1_low:
                            # Reversal candle: strong close or hammer
                            if close_pos >= 0.60 or lower_wick >= 0.35:
                                valid = True
                                floor_p = b1_low
                                ceiling_p = mid_peak
                                
                elif setup_type == 'Wyckoff_Spring_Reclaim':
                    # Prior 30-day low
                    p_lows = mat[max(0, i-40) : i-1, 2]
                    p_low = np.min(p_lows)
                    p_highs = mat[max(0, i-40) : i-1, 1]
                    mid_peak = np.max(p_highs)
                    
                    # Dips below p_low (sweep) and closes back above p_low (reclaim)
                    if l < p_low and c > p_low and mid_peak >= p_low * 1.05:
                        if lower_wick >= 0.35: # Rejection of the lows
                            valid = True
                            floor_p = p_low
                            ceiling_p = mid_peak
                            
                if not valid:
                    continue
                    
                # Stop loss below floor
                stop_loss = floor_p - 0.4 * cur_atr
                risk_pct = (c - stop_loss) / c
                if risk_pct > 0.045 or risk_pct < 0.015:
                    continue
                if (ceiling_p - c) / c < 1.5 * risk_pct:
                    continue
                    
                # Execute next day
                entry_date = dates[i+1]
                entry_p = mat[i+1, 0] # Open of next day
                stop_p = stop_loss
                t1_p = entry_p * 1.035 # +3.5% partial
                runner_target = min(ceiling_p, entry_p * 1.15)
                
                hit_t1 = False
                t1_ret = 0.0
                for j in range(i+1, min(n, i+22)):
                    bj_h = mat[j, 1]
                    bj_l = mat[j, 2]
                    bj_o = mat[j, 0]
                    bj_c = mat[j, 3]
                    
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
                        if bj_h >= runner_target:
                            t2_ret = (runner_target - entry_p) / entry_p - 0.0028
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
        print(f"      RESULTS: {setup_type} (Total Trades: {len(tdf)})", flush=True)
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
            print(f"[{sub_name}]")
            print(f"  Trades:        {nt} ({nt/3.0:.1f}/yr | {nt/(3.0*52):.1f} calls/wk)")
            print(f"  Win Rate:      {wr*100:.2f}% (95% Wilson CI: [{ci_l*100:.1f}%, {ci_h*100:.1f}%])")
            print(f"  Profit Factor: {pf:.2f}")
            print(f"  Avg Win:       +{wins['pnl'].mean()*100:.2f}% | Avg Loss: {losses['pnl'].mean()*100:.2f}%")
            print(f"  Expectancy:    +{sub['pnl'].mean()*100:.2f}% per trade")
            print(f"  Exit Breakdown: {dict(sub['reason'].value_counts())}")

if __name__ == '__main__':
    run_fast_support_bounce()
