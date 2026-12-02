import json, glob, os, time
import numpy as np
import pandas as pd

def calculate_rsi(series, period=14):
    delta = pd.Series(series).diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / (loss + 1e-9)
    return (100 - (100 / (1 + rs))).values

files = glob.glob('data/ohlcv_1m_full/*.json')[:250] # Test on 250 liquid stocks
print(f"Scanning {len(files)} symbols on 1-Hour timeframe with 15-Minute confirmation...")

all_trades = []
t0 = time.time()

for f_path in files:
    sym = os.path.basename(f_path).replace('.json', '')
    try:
        with open(f_path) as fp:
            d = json.load(fp)
        candles = d.get('candles', [])
        if len(candles) < 5000:
            continue
        
        df = pd.DataFrame(candles, columns=['dt', 'o', 'h', 'l', 'c', 'v'])
        df['dt'] = pd.to_datetime(df['dt'])
        df = df.set_index('dt')
        
        # 1-Hour resample (filtering market hours 09:15 to 15:30)
        df_1h = df.resample('1h').agg({'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last', 'v': 'sum'}).dropna()
        if len(df_1h) < 150:
            continue
            
        h1_dates = df_1h.index.strftime('%Y-%m-%d %H:%M').values
        h1_highs = df_1h['h'].values
        h1_lows = df_1h['l'].values
        h1_closes = df_1h['c'].values
        h1_vols = df_1h['v'].values
        n = len(df_1h)
        
        rsi14 = calculate_rsi(h1_closes, 14)
        vol_sma20 = pd.Series(h1_vols).rolling(20).mean().values
        
        # Scan 1-Hour bars
        for i in range(70, n - 20):
            cur_c = h1_closes[i]
            prev_c = h1_closes[i - 1]
            cur_rsi = rsi14[i]
            cur_vol = h1_vols[i]
            avg_v = vol_sma20[i - 1]
            
            if np.isnan(cur_rsi) or cur_rsi < 48 or cur_rsi > 75:
                continue
            if np.isnan(avg_v) or avg_v <= 0 or cur_vol < avg_v * 1.25:
                continue
                
            # Test cup lengths: 25 to 55 1H bars (4 to 9 trading days)
            # handle lengths: 4 to 12 1H bars (1 to 2 trading days)
            detected = None
            for handle_len in [4, 6, 9]:
                for cup_len in [25, 35, 45, 55]:
                    total_len = cup_len + handle_len
                    if i < total_len + 20: continue
                    
                    start_cup = i - total_len
                    mid_cup = i - handle_len
                    
                    # 1. Left Rim (Peak in first 8 bars)
                    left_rim = np.max(h1_highs[start_cup : start_cup + 8])
                    left_rim_idx = start_cup + np.argmax(h1_highs[start_cup : start_cup + 8])
                    
                    # 2. Right Rim (Peak in 5 bars before handle)
                    right_rim = np.max(h1_highs[mid_cup - 5 : mid_cup + 2])
                    
                    # 3. Horizontal Alignment <= 3.0%
                    if abs(right_rim - left_rim) / max(left_rim, right_rim) > 0.030:
                        continue
                    rim = max(left_rim, right_rim)
                    
                    # 4. Absolute Ceiling Rule: No bar higher than rim * 1.015
                    if np.max(h1_highs[start_cup : i]) > rim * 1.015:
                        continue
                        
                    # 5. Cup Bottom & Depth
                    cup_bottom = np.min(h1_lows[left_rim_idx : mid_cup])
                    bottom_idx = left_rim_idx + np.argmin(h1_lows[left_rim_idx : mid_cup])
                    depth = (rim - cup_bottom) / rim
                    if depth < 0.06 or depth > 0.22: # 6% to 22% depth on 1H
                        continue
                        
                    # 6. Symmetrical Centered Bowl
                    cup_span = mid_cup - left_rim_idx
                    if cup_span < 10: continue
                    bottom_pos = (bottom_idx - left_rim_idx) / cup_span
                    if bottom_pos < 0.28 or bottom_pos > 0.72:
                        continue
                        
                    # 7. U-Shape Rounding Base: At least 3 bars in bottom quartile
                    bottom_q = cup_bottom + 0.25 * (rim - cup_bottom)
                    if np.sum(h1_lows[left_rim_idx : mid_cup] <= bottom_q) < 3:
                        continue
                        
                    # 8. Handle Pullback & Support
                    handle_low = np.min(h1_lows[mid_cup : i])
                    handle_depth = (rim - handle_low) / rim
                    handle_ratio = handle_depth / depth
                    if handle_depth < 0.015 or handle_ratio < 0.15 or handle_ratio > 0.45:
                        continue
                        
                    # 9. Breakout Execution
                    if cur_c > rim * 0.998 and prev_c <= rim * 1.010 and cur_c <= rim * 1.035:
                        # 10. Prior Uptrend
                        prior_start = max(0, start_cup - 25)
                        prior_ret = (h1_highs[left_rim_idx] - np.min(h1_lows[prior_start : start_cup])) / np.min(h1_lows[prior_start : start_cup])
                        if prior_ret < 0.08: # +8% prior run on 1H
                            continue
                            
                        detected = {
                            'symbol': sym,
                            'date': h1_dates[i],
                            'entry_p': cur_c,
                            'rim': rim,
                            'handle_low': handle_low,
                            'depth_pct': depth * 100,
                            'handle_depth_pct': handle_depth * 100,
                            'bar_i': i
                        }
                        break
                if detected: break
                
            if detected:
                # Simulate swing trade execution on 1H bars (holding up to 45 1H bars = ~7 trading days)
                entry_p = detected['entry_p']
                sl_p = detected['handle_low'] * 0.995 # 0.5% below handle low
                risk_pct = (entry_p - sl_p) / entry_p
                if risk_pct < 0.020: sl_p = entry_p * 0.980
                elif risk_pct > 0.060: sl_p = entry_p * 0.940
                
                t1_p = entry_p * 1.06 # +6% Target on 1H
                t2_p = entry_p * 1.10 # +10% Target
                
                exit_p = entry_p
                exit_reason = 'TIME_EXIT'
                t1_hit = False
                bars_held = 0
                
                for bi in range(detected['bar_i'] + 1, min(n, detected['bar_i'] + 45)):
                    b_h = h1_highs[bi]
                    b_l = h1_lows[bi]
                    b_c = h1_closes[bi]
                    bars_held += 1
                    
                    if b_l <= sl_p:
                        exit_p = sl_p
                        exit_reason = 'STOP_LOSS'
                        break
                    if not t1_hit and b_h >= t1_p:
                        t1_hit = True
                        sl_p = entry_p * 1.002 # Move stop to breakeven
                    if b_h >= t2_p:
                        exit_p = t2_p
                        exit_reason = 'TARGET_2_HIT'
                        break
                    if bi == min(n, detected['bar_i'] + 45) - 1:
                        exit_p = b_c
                        
                net_pct = ((exit_p - entry_p) / entry_p - 0.0028) * 100
                all_trades.append({
                    'symbol': sym,
                    'entry_date': detected['date'],
                    'entry_p': round(float(entry_p), 2),
                    'exit_p': round(float(exit_p), 2),
                    'rim': round(float(detected['rim']), 2),
                    'net_pct': round(float(net_pct), 2),
                    'exit_reason': exit_reason,
                    'bars_held': bars_held,
                    'depth_pct': round(float(detected['depth_pct']), 1),
                    'handle_depth_pct': round(float(detected['handle_depth_pct']), 1)
                })
    except Exception as e:
        pass

print(f"\nExecution finished in {time.time()-t0:.1f}s!")
print(f"Total 1-Hour Cup & Handle Trades: {len(all_trades)}")

if all_trades:
    wins = [t for t in all_trades if t['net_pct'] > 0]
    losses = [t for t in all_trades if t['net_pct'] <= 0]
    wr = len(wins) / len(all_trades) * 100
    gross_win = sum(t['net_pct'] for t in wins)
    gross_loss = abs(sum(t['net_pct'] for t in losses))
    pf = gross_win / (gross_loss + 1e-9)
    
    print(f"Wins: {len(wins)} | Losses: {len(losses)} | Win Rate: {wr:.1f}%")
    print(f"Profit Factor: {pf:.2f}")
    print(f"Total Net Return: {sum(t['net_pct'] for t in all_trades):.1f}%")
    
    # Estimate trades per week (over 17 months ~ 73 weeks)
    calls_per_week = len(all_trades) / 73.0
    print(f"Calls per Week: {calls_per_week:.2f}")
    
    print("\nSAMPLE 1-HOUR TEXTBOOK CUP & HANDLE CALLS:")
    for t in all_trades[:15]:
        sym = t['symbol']
        ed = t['entry_date']
        ep = t['entry_p']
        xp = t['exit_p']
        np_val = t['net_pct']
        bh = t['bars_held']
        rsn = t['exit_reason']
        print(f"{sym:12s} | Entry: {ed} @ Rs {ep:7.2f} | Out: Rs {xp:7.2f} | Net: {np_val:+6.1f}% | Held: {bh:2d}h | {rsn}")
