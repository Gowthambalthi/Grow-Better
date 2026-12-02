import json
import glob
import os
import numpy as np
import math

def calculate_wilson_ci(wins, total):
    if total == 0: return 0.0, 0.0, 0.0
    z = 1.959964
    p = wins / total
    denom = 1 + z**2 / total
    centre = p + z**2 / (2 * total)
    adj_sd = math.sqrt((p * (1 - p) + z**2 / (4 * total)) / total)
    return round(p * 100, 2), round((centre - z * adj_sd) / denom * 100, 2), round((centre + z * adj_sd) / denom * 100, 2)

def test_variations():
    stock_files = glob.glob('data/ohlcv_3y/*.json')
    FRICTION_PCT = 0.0028
    
    # Store candidates first to test multiple execution models on identical setups
    breakout_events = []
    
    for fpath in stock_files:
        sym = os.path.basename(fpath).replace('.json', '')
        try:
            with open(fpath) as f:
                d = json.load(f)
            candles = d.get('candles', [])
            if len(candles) < 300: continue
            
            dates = [c[0] for c in candles]
            opens = np.array([c[1] for c in candles], dtype=float)
            highs = np.array([c[2] for c in candles], dtype=float)
            lows = np.array([c[3] for c in candles], dtype=float)
            closes = np.array([c[4] for c in candles], dtype=float)
            vols = np.array([c[5] for c in candles], dtype=float)
            n = len(candles)
            
            # ATR
            tr = np.zeros(n)
            tr[0] = highs[0] - lows[0]
            for t in range(1, n):
                tr[t] = max(highs[t] - lows[t], abs(highs[t] - closes[t-1]), abs(lows[t] - closes[t-1]))
            atr = np.zeros(n)
            atr[13] = np.mean(tr[:14])
            for t in range(14, n):
                atr[t] = (atr[t-1] * 13 + tr[t]) / 14.0
            avg_vol_20 = np.zeros(n)
            for t in range(19, n):
                avg_vol_20[t] = np.mean(vols[t-19:t+1])
                
            last_event_bar = -50
            for i in range(250, n - 20):
                if i - last_event_bar < 25: continue
                prior_250_highs = highs[i-250:i]
                
                valid = False
                for b_len in [25, 35, 45]:
                    base_highs = highs[i-b_len:i]
                    base_lows = lows[i-b_len:i]
                    ceil = float(np.max(base_highs))
                    if np.max(prior_250_highs) > ceil * 1.005: continue
                    flr = float(np.min(base_lows))
                    depth = (ceil - flr) / ceil
                    if not (0.05 <= depth <= 0.18): continue
                    
                    touches = 0
                    last_t = -10
                    for t_idx in range(i-b_len, i):
                        if highs[t_idx] >= ceil * 0.988:
                            if t_idx - last_t >= 3:
                                touches += 1
                                last_t = t_idx
                    if touches >= 3:
                        valid = True
                        best = (ceil, flr, depth, b_len)
                        break
                        
                if not valid: continue
                ceil, flr, depth, b_len = best
                
                # Breakout checks
                if closes[i] <= ceil or closes[i] <= opens[i]: continue
                if closes[i] > ceil + 0.6 * atr[i]: continue
                if avg_vol_20[i-1] < 100000 or vols[i] < 1.8 * avg_vol_20[i-1]: continue
                
                last_event_bar = i
                breakout_events.append({
                    'sym': sym,
                    'bar_idx': i,
                    'date': dates[i],
                    'ceil': ceil,
                    'flr': flr,
                    'atr': atr[i],
                    'b_close': closes[i],
                    'b_low': lows[i],
                    'b_prev_low': lows[i-1],
                    'candles': candles[i:min(n, i+50)]
                })
        except Exception:
            pass
            
    print(f'Total verified 52W High Breakout Setups: {len(breakout_events)}')
    
    # Models to test:
    # Model 1: Next-day Open Entry, Stop at Breakout Low
    # Model 2: Next-day Open Entry, Stop below Base Floor (Structural Stop)
    # Model 3: Next-day Open Entry, Stop below Neckline - 1.0*ATR
    # Model 4: Phase 4 Retest Entry (Limit order at Ceiling within 5 bars, Stop at Base Floor)
    
    models = ['Model 1 (Stop at Break Low)', 
              'Model 2 (Stop below Base Floor)', 
              'Model 3 (Stop below Ceil - 1 ATR)',
              'Model 4 (Retest Limit at Ceiling)']
              
    for mod in models:
        r_list = []
        wins = 0
        targets = 0
        stops = 0
        
        for ev in breakout_events:
            c_fwd = ev['candles']
            if len(c_fwd) < 5: continue
            
            ceil = ev['ceil']
            flr = ev['flr']
            atr = ev['atr']
            
            if 'Model 1' in mod:
                entry = c_fwd[1][1] # Next day open
                sl = min(ev['b_low'], ev['b_prev_low'])
                risk = entry - sl
                if risk < entry * 0.02: sl = entry * 0.97; risk = entry - sl
                target = ceil + (ceil - flr)
                if (target - entry) < 1.8 * risk: target = entry + 2.0 * risk
                start_bar = 2
            elif 'Model 2' in mod:
                entry = c_fwd[1][1] # Next day open
                sl = flr # Structural stop below entire base floor
                risk = entry - sl
                target = ceil + 1.5 * (ceil - flr) # Measured move extension
                start_bar = 2
            elif 'Model 3' in mod:
                entry = c_fwd[1][1]
                sl = ceil - 1.0 * atr # Neckline buffer stop
                risk = entry - sl
                if risk < entry * 0.025: sl = entry * 0.96; risk = entry - sl
                target = ceil + 1.5 * (ceil - flr)
                start_bar = 2
            elif 'Model 4' in mod:
                # Must pull back to touch ceiling within first 5 bars
                filled = False
                fill_bar = -1
                for bar_i in range(1, min(6, len(c_fwd))):
                    if c_fwd[bar_i][3] <= ceil: # Low touches ceiling
                        entry = ceil
                        filled = True
                        fill_bar = bar_i
                        break
                if not filled:
                    continue # No entry if no retest
                sl = flr # Stop below base floor
                risk = entry - sl
                target = ceil + 1.5 * (ceil - flr)
                start_bar = fill_bar + 1
                
            # Simulate forward
            exit_p = None
            exit_r = None
            for b_i in range(start_bar, len(c_fwd)):
                o, h, l, c = c_fwd[b_i][1], c_fwd[b_i][2], c_fwd[b_i][3], c_fwd[b_i][4]
                if l <= sl:
                    exit_p = min(o, sl) if o < sl else sl
                    exit_r = 'STOP'
                    break
                if h >= target:
                    exit_p = max(o, target) if o > target else target
                    exit_r = 'TARGET'
                    break
            if exit_p is None:
                exit_p = c_fwd[-1][4]
                exit_r = 'TIME'
                
            net_pnl_pct = (exit_p - entry) / entry - FRICTION_PCT
            r = (entry * net_pnl_pct) / risk
            r_list.append(r)
            if r > 0: wins += 1
            if exit_r == 'TARGET': targets += 1
            elif exit_r == 'STOP': stops += 1
            
        wr, wr_l, wr_h = calculate_wilson_ci(wins, len(r_list))
        mean_r = round(float(np.mean(r_list)), 3) if r_list else 0
        total_r = round(float(np.sum(r_list)), 1)
        gross_w = sum(r for r in r_list if r > 0)
        gross_l = abs(sum(r for r in r_list if r < 0)) if any(r < 0 for r in r_list) else 0.001
        pf = round(gross_w / gross_l, 2)
        
        print(f'\n--- {mod} ---')
        print(f'Trades: {len(r_list)} | Win Rate: {wr}% [{wr_l}%, {wr_h}%] | PF: {pf} | Expectancy: {mean_r:+.3f}R | Total R: {total_r:+.1f}R')
        print(f'Targets: {targets} ({targets/len(r_list)*100:.1f}%) | Stops: {stops} ({stops/len(r_list)*100:.1f}%)')

if __name__ == '__main__':
    test_variations()
