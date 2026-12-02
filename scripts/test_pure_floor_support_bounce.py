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

def run_tight_floor_bounce():
    print("Testing Tight Structural Floor Support Bounce across 3 years...", flush=True)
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
            v = mat[:, 4]
            c = mat[:, 3]
            h = mat[:, 1]
            l = mat[:, 2]
            n = len(c)
            
            v_sma = np.convolve(v, np.ones(20)/20, mode='valid')
            v_sma = np.pad(v_sma, (19, 0), constant_values=np.nan)
            
            alpha200 = 2.0 / 201
            ema200 = np.zeros(n)
            ema200[0] = c[0]
            for t in range(1, n):
                ema200[t] = alpha200 * c[t] + (1 - alpha200) * ema200[t-1]
                
            stock_data[sym] = {
                'dates': dates,
                'mat': mat,
                'v_sma': v_sma,
                'ema200': ema200
            }
        except:
            continue
            
    print(f"Loaded {len(stock_data)} stocks.", flush=True)
    split_date = '2025-09-16'
    
    trades = []
    
    for sym, d in stock_data.items():
        mat = d['mat']
        dates = d['dates']
        v_sma = d['v_sma']
        ema200 = d['ema200']
        n = len(dates)
        
        last_trade = -99
        for i in range(70, n - 22):
            if i <= last_trade + 8:
                continue
            o = mat[i, 0]
            h = mat[i, 1]
            l = mat[i, 2]
            c = mat[i, 3]
            v = mat[i, 4]
            sma_v = v_sma[i]
            
            if np.isnan(sma_v) or sma_v < 15000:
                continue
            if c <= o or h == l: # Green candle
                continue
            if c < ema200[i]: # Health check: stock is not in macro death spiral
                continue
                
            # Search for prior structural floor established 15 to 60 bars ago
            sub_l = mat[max(0, i-60) : i-12, 2]
            min_idx = np.argmin(sub_l)
            b1_low = sub_l[min_idx]
            actual_b1_idx = max(0, i-60) + min_idx
            
            # intermediate peak must be at least 7% above floor
            mid_peak = np.max(mat[actual_b1_idx : i, 1])
            if mid_peak < b1_low * 1.07:
                continue
                
            # Retest of the floor:
            # The test low comes within 1.5% of floor (or sweeps by <= 1.0%)
            # and current close reclaims / holds within 1.8% of the floor
            if abs(l - b1_low) / b1_low > 0.02 or c < b1_low:
                continue
            if (c - b1_low) / b1_low > 0.025: # Don't buy if already bounced >2.5% away!
                continue
                
            # Bullish rejection: Hammer or close in top 35% of bar
            lower_wick = (min(o, c) - l) / (h - l)
            close_pos = (c - l) / (h - l)
            if lower_wick < 0.30 and close_pos < 0.65:
                continue
                
            # Volume check: at least 0.9x SMA20
            if v < 0.9 * sma_v:
                continue
                
            # Entry: Next day Open
            entry_date = dates[i+1]
            entry_p = mat[i+1, 0]
            
            # Structural floor stop: 1.2% below the floor
            stop_p = b1_low * 0.988
            risk_pct = (entry_p - stop_p) / entry_p
            if risk_pct > 0.04 or risk_pct < 0.01:
                continue # Tight institutional risk (1% to 4%)
                
            # Targets
            t1_p = entry_p * 1.035 # +3.5% partial
            t2_ceiling = min(mid_peak, entry_p * 1.15) # Ceiling or max 15%
            
            hit_t1 = False
            t1_ret = 0.0
            
            for j in range(i+1, min(n, i+22)):
                bj_h = mat[j, 1]
                bj_l = mat[j, 2]
                bj_o = mat[j, 0]
                bj_c = mat[j, 3]
                
                if not hit_t1:
                    # Check stop
                    if bj_l <= stop_p:
                        pnl = (min(bj_o, stop_p) - entry_p) / entry_p - 0.0028
                        trades.append({'symbol': sym, 'date': entry_date, 'pnl': pnl, 'win': pnl > 0, 'reason': 'Stop Loss', 'is_oos': entry_date >= split_date})
                        last_trade = j
                        break
                    # Check T1 (+3.5%)
                    elif bj_h >= t1_p:
                        hit_t1 = True
                        t1_ret = (t1_p - entry_p) / entry_p - 0.0028
                        stop_p = entry_p * 1.0028 # Trail stop to Breakeven
                else:
                    # After T1 hit: manage runner 50%
                    # User's Surveillance rule: if candle closes below prior low or hits ceiling
                    prior_l = mat[j-1, 2]
                    if bj_h >= t2_ceiling:
                        t2_ret = (t2_ceiling - entry_p) / entry_p - 0.0028
                        blended = 0.5 * t1_ret + 0.5 * t2_ret
                        trades.append({'symbol': sym, 'date': entry_date, 'pnl': blended, 'win': True, 'reason': 'Ceiling Hit', 'is_oos': entry_date >= split_date})
                        last_trade = j
                        break
                    elif bj_c < prior_l and (bj_c - entry_p)/entry_p >= 0.035:
                        # Reversal / weakness after hitting +3.5%: lock in runner
                        t2_ret = (bj_c - entry_p) / entry_p - 0.0028
                        blended = 0.5 * t1_ret + 0.5 * t2_ret
                        trades.append({'symbol': sym, 'date': entry_date, 'pnl': blended, 'win': True, 'reason': 'Reversal Profit Lock', 'is_oos': entry_date >= split_date})
                        last_trade = j
                        break
                    elif bj_l <= stop_p:
                        # Stopped out at Breakeven
                        blended = 0.5 * t1_ret
                        trades.append({'symbol': sym, 'date': entry_date, 'pnl': blended, 'win': True, 'reason': 'BE Trailed', 'is_oos': entry_date >= split_date})
                        last_trade = j
                        break
            else:
                last_c = mat[min(n-1, i+21), 3]
                if not hit_t1:
                    pnl = (last_c - entry_p) / entry_p - 0.0028
                else:
                    t2_ret = (last_c - entry_p) / entry_p - 0.0028
                    pnl = 0.5 * t1_ret + 0.5 * t2_ret
                trades.append({'symbol': sym, 'date': entry_date, 'pnl': pnl, 'win': pnl > 0, 'reason': 'Time Exit', 'is_oos': entry_date >= split_date})
                last_trade = i + 21

    tdf = pd.DataFrame(trades)
    print(f"\n=======================================================")
    print(f"   ENGINE 4: TIGHT FLOOR SUPPORT BOUNCE BACKTEST      ")
    print(f"=======================================================")
    print(f"Total Trades Identified: {len(tdf)}")
    
    if len(tdf) == 0:
        return
        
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
        print(f"  Avg Win:       +{wins['pnl'].mean()*100:.2f}%")
        print(f"  Avg Loss:      {losses['pnl'].mean()*100:.2f}%")
        print(f"  Expectancy:    +{sub['pnl'].mean()*100:.2f}% per trade")
        print(f"  Exit Breakdown:")
        for r, c in sub['reason'].value_counts().items():
            print(f"    - {r}: {c} ({c/nt*100:.1f}%)")

if __name__ == '__main__':
    run_tight_floor_bounce()
