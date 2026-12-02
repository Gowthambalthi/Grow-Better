import json, os, glob
import numpy as np
import pandas as pd

with open('data/universe_filtered.json') as f:
    univ = json.load(f)
symbols = [s['symbol'] for s in univ['stocks']]

def calculate_rsi(series, period=14):
    delta = pd.Series(series).diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / (loss + 1e-9)
    return (100 - (100 / (1 + rs))).values

perfect_cups = []

for sym in symbols[:400]:
    file_path = f'data/ohlcv_3y/{sym}.json'
    if not os.path.exists(file_path):
        continue
    try:
        with open(file_path) as f:
            d = json.load(f)
        candles = d.get('candles', [])
        if len(candles) < 150:
            continue
        
        dates = [c[0][:10] for c in candles]
        opens = np.array([c[1] for c in candles], dtype=float)
        highs = np.array([c[2] for c in candles], dtype=float)
        lows = np.array([c[3] for c in candles], dtype=float)
        closes = np.array([c[4] for c in candles], dtype=float)
        vols = np.array([c[5] for c in candles], dtype=float)
        n = len(candles)
        
        rsi14 = calculate_rsi(closes, 14)
        vol_sma20 = pd.Series(vols).rolling(20).mean().values

        # Scan for completed textbook Cup & Handles
        for i in range(100, n - 1):
            cur_c = closes[i]
            prev_c = closes[i - 1]
            cur_rsi = rsi14[i]
            cur_vol = vols[i]
            avg_v = vol_sma20[i - 1]

            if np.isnan(cur_rsi) or cur_rsi < 50 or cur_rsi > 75:
                continue
            if np.isnan(avg_v) or avg_v <= 0 or cur_vol < avg_v * 1.25:
                continue

            # Test cup lengths: 35 to 80 days, handle lengths: 5 to 18 days
            for handle_len in [6, 10, 15]:
                for cup_len in [35, 50, 65, 80]:
                    total_len = cup_len + handle_len
                    if i < total_len + 30:
                        continue
                    
                    start_cup = i - total_len
                    mid_cup = i - handle_len # Where cup ends and handle begins
                    
                    # 1. Left Rim (Peak in the first 12 bars of cup)
                    left_rim = np.max(highs[start_cup : start_cup + 12])
                    left_rim_idx = start_cup + np.argmax(highs[start_cup : start_cup + 12])
                    
                    # 2. Right Rim (Peak in the last 8 bars before handle)
                    right_rim = np.max(highs[mid_cup - 8 : mid_cup + 2])
                    right_rim_idx = (mid_cup - 8) + np.argmax(highs[mid_cup - 8 : mid_cup + 2])
                    
                    # 3. Horizontal Resistance Alignment (<= 3.0% tolerance)
                    rim_diff = abs(right_rim - left_rim) / max(left_rim, right_rim)
                    if rim_diff > 0.030:
                        continue
                    
                    rim = max(left_rim, right_rim)
                    
                    # 4. Absolute Ceiling Rule: No bar in cup or handle higher than rim * 1.015
                    base_max = np.max(highs[start_cup : i])
                    if base_max > rim * 1.015:
                        continue
                    
                    # 5. Cup Bottom & Depth
                    cup_bottom = np.min(lows[left_rim_idx : mid_cup])
                    bottom_idx = left_rim_idx + np.argmin(lows[left_rim_idx : mid_cup])
                    
                    depth = (rim - cup_bottom) / rim
                    if depth < 0.12 or depth > 0.38:
                        continue
                    
                    # 6. Symmetrical Centered Bowl (Bottom in 30% - 70% of cup)
                    cup_span = mid_cup - left_rim_idx
                    if cup_span < 15:
                        continue
                    bottom_pos = (bottom_idx - left_rim_idx) / cup_span
                    if bottom_pos < 0.28 or bottom_pos > 0.72:
                        continue
                    
                    # 7. U-Shape Rounding Check: At least 3 bars in bottom quartile of depth
                    bottom_quartile = cup_bottom + 0.25 * (rim - cup_bottom)
                    bars_at_bottom = np.sum(lows[left_rim_idx : mid_cup] <= bottom_quartile)
                    if bars_at_bottom < 3:
                        continue
                    
                    # 8. Handle Pullback & Support
                    handle_low = np.min(lows[mid_cup : i])
                    handle_depth = (rim - handle_low) / rim
                    handle_ratio = handle_depth / depth
                    
                    # Handle must retrace between 15% and 45% of cup depth
                    if handle_depth < 0.02 or handle_ratio < 0.15 or handle_ratio > 0.45:
                        continue
                    
                    # 9. Breakout Execution
                    if cur_c > rim * 0.998 and prev_c <= rim * 1.010 and cur_c <= rim * 1.035:
                        # 10. Prior Uptrend leading into cup (+15% advance prior to cup)
                        prior_start = max(0, start_cup - 40)
                        prior_ret = (highs[left_rim_idx] - np.min(lows[prior_start : start_cup])) / np.min(lows[prior_start : start_cup])
                        if prior_ret < 0.15:
                            continue
                        
                        perfect_cups.append({
                            'symbol': sym,
                            'date': dates[i],
                            'entry_price': round(float(cur_c), 2),
                            'rim': round(float(rim), 2),
                            'left_rim': round(float(left_rim), 2),
                            'right_rim': round(float(right_rim), 2),
                            'cup_bottom': round(float(cup_bottom), 2),
                            'handle_low': round(float(handle_low), 2),
                            'cup_depth_pct': round(float(depth * 100), 1),
                            'handle_depth_pct': round(float(handle_depth * 100), 1),
                            'bottom_pos': round(float(bottom_pos), 2),
                            'rsi': round(float(cur_rsi), 1),
                            'vol_surge': round(float(cur_vol / avg_v), 2),
                            'prior_uptrend_pct': round(float(prior_ret * 100), 1)
                        })
                        break
                if perfect_cups and perfect_cups[-1]['date'] == dates[i] and perfect_cups[-1]['symbol'] == sym:
                    break
    except Exception as e:
        pass

print(f'Total Textbook Perfect Cups Detected: {len(perfect_cups)}')
for c in perfect_cups[:20]:
    sym = c['symbol']
    dt = c['date']
    ep = c['entry_price']
    rim = c['rim']
    dp = c['cup_depth_pct']
    hp = c['handle_depth_pct']
    pu = c['prior_uptrend_pct']
    print(f"{sym:12s} | Date: {dt} | Entry: Rs {ep:7.2f} | Rim: Rs {rim:7.2f} | CupDepth: {dp:4.1f}% | HandleDepth: {hp:4.1f}% | PriorRun: +{pu:4.1f}%")
