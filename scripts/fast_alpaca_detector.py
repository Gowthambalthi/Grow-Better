import json
import glob
import os
import numpy as np
from scipy.signal import argrelextrema

def find_patterns_for_stock(candles, smoothing=3, window_range=5):
    # candles: list of [date, open, high, low, close, volume]
    if len(candles) < 80:
        return []
    
    dates = [c[0] for c in candles]
    closes = np.array([c[4] for c in candles], dtype=float)
    highs = np.array([c[2] for c in candles], dtype=float)
    lows = np.array([c[3] for c in candles], dtype=float)
    vols = np.array([c[5] for c in candles], dtype=float)
    
    # 1. Smooth prices
    kernel = np.ones(smoothing) / smoothing
    smooth_prices = np.convolve(closes, kernel, mode='valid')
    offset = smoothing - 1
    
    # 2. Local extrema on smoothed prices
    loc_max = argrelextrema(smooth_prices, np.greater)[0] + offset
    loc_min = argrelextrema(smooth_prices, np.less)[0] + offset
    
    # 3. Map to exact price in window_range
    extrema = []
    n = len(closes)
    for idx in loc_max:
        if window_range <= idx < n - window_range:
            start_i = max(0, idx - window_range)
            end_i = min(n, idx + window_range + 1)
            exact_idx = start_i + np.argmax(highs[start_i:end_i])
            extrema.append((exact_idx, highs[exact_idx], 'max'))
            
    for idx in loc_min:
        if window_range <= idx < n - window_range:
            start_i = max(0, idx - window_range)
            end_i = min(n, idx + window_range + 1)
            exact_idx = start_i + np.argmin(lows[start_i:end_i])
            extrema.append((exact_idx, lows[exact_idx], 'min'))
            
    if not extrema:
        return []
        
    # Sort by index and deduplicate
    extrema.sort(key=lambda x: x[0])
    
    # Strict alternation
    alt = []
    for item in extrema:
        if not alt:
            alt.append(item)
        else:
            prev_idx, prev_val, prev_type = alt[-1]
            if item[2] != prev_type:
                alt.append(item)
            else:
                if item[2] == 'max' and item[1] > prev_val:
                    alt[-1] = item
                elif item[2] == 'min' and item[1] < prev_val:
                    alt[-1] = item
                    
    patterns = []
    
    # Scan windows of 5 consecutive points
    for i in range(5, len(alt) + 1):
        w = alt[i-5:i]
        indices = [pt[0] for pt in w]
        vals = [pt[1] for pt in w]
        types = [pt[2] for pt in w]
        
        # Only interested in patterns completing in 2026
        if dates[indices[-1]] < '2026-01-01':
            continue
            
        # Pattern 1: Inverse Head & Shoulders (IHS)
        # Sequence: min, max, min, max, min
        if types == ['min', 'max', 'min', 'max', 'min']:
            ls, nl1, head, nl2, rs = vals
            idx_ls, idx_nl1, idx_head, idx_nl2, idx_rs = indices
            
            # Head must be strictly lower than both shoulders
            if head < ls and head < rs:
                neck_avg = (nl1 + nl2) / 2.0
                # Neckline alignment within 3.5%
                if abs(nl1 - nl2) / neck_avg <= 0.035:
                    # Shoulders should be roughly proportional (within 8% of each other)
                    if abs(ls - rs) / neck_avg <= 0.08:
                        # Depth of head
                        depth = (neck_avg - head) / neck_avg
                        if depth >= 0.08: # at least 8% deep
                            # Check breakout after right shoulder
                            neckline = max(nl1, nl2)
                            breakout_found = False
                            for b_idx in range(idx_rs + 1, min(n, idx_rs + 25)):
                                if closes[b_idx] > neckline:
                                    avg_vol = np.mean(vols[max(0, b_idx-20):b_idx])
                                    vol_ratio = vols[b_idx] / avg_vol if avg_vol > 0 else 1.0
                                    fwd = highs[b_idx+1:min(n, b_idx+15)]
                                    max_fwd = np.max(fwd) if len(fwd) > 0 else closes[b_idx]
                                    gain = (max_fwd - closes[b_idx]) / closes[b_idx]
                                    
                                    patterns.append({
                                        'type': 'Inverse Head & Shoulders',
                                        'ls_date': dates[idx_ls], 'ls_price': round(ls, 2),
                                        'nl1_date': dates[idx_nl1], 'nl1_price': round(nl1, 2),
                                        'head_date': dates[idx_head], 'head_price': round(head, 2),
                                        'nl2_date': dates[idx_nl2], 'nl2_price': round(nl2, 2),
                                        'rs_date': dates[idx_rs], 'rs_price': round(rs, 2),
                                        'neckline': round(neckline, 2),
                                        'depth_pct': round(depth * 100, 1),
                                        'break_date': dates[b_idx],
                                        'break_close': round(closes[b_idx], 2),
                                        'vol_surge': round(vol_ratio, 1),
                                        'gain_pct': round(gain * 100, 1)
                                    })
                                    breakout_found = True
                                    break
                                    
        # Pattern 2: Double Bottom ('W')
        # Subsequence: min, max, min
        if types[2:] == ['min', 'max', 'min']:
            b1, peak, b2 = vals[2], vals[3], vals[4]
            idx_b1, idx_peak, idx_b2 = indices[2], indices[3], indices[4]
            
            # Bottoms must be within 2% of each other
            if abs(b1 - b2) / min(b1, b2) <= 0.02:
                depth = (peak - min(b1, b2)) / min(b1, b2)
                if depth >= 0.08:
                    for b_idx in range(idx_b2 + 1, min(n, idx_b2 + 25)):
                        if closes[b_idx] > peak:
                            avg_vol = np.mean(vols[max(0, b_idx-20):b_idx])
                            vol_ratio = vols[b_idx] / avg_vol if avg_vol > 0 else 1.0
                            fwd = highs[b_idx+1:min(n, b_idx+15)]
                            max_fwd = np.max(fwd) if len(fwd) > 0 else closes[b_idx]
                            gain = (max_fwd - closes[b_idx]) / closes[b_idx]
                            
                            patterns.append({
                                'type': 'Double Bottom (W)',
                                'b1_date': dates[idx_b1], 'b1_price': round(b1, 2),
                                'peak_date': dates[idx_peak], 'peak_price': round(peak, 2),
                                'b2_date': dates[idx_b2], 'b2_price': round(b2, 2),
                                'neckline': round(peak, 2),
                                'depth_pct': round(depth * 100, 1),
                                'break_date': dates[b_idx],
                                'break_close': round(closes[b_idx], 2),
                                'vol_surge': round(vol_ratio, 1),
                                'gain_pct': round(gain * 100, 1)
                            })
                            break
                            
    return patterns

if __name__ == '__main__':
    stock_files = glob.glob('data/ohlcv_3y/*.json')
    print(f'Scanning {len(stock_files)} stocks...')
    
    all_ihs = []
    all_w = []
    
    for fpath in stock_files:
        sym = os.path.basename(fpath).replace('.json', '')
        try:
            with open(fpath) as f:
                d = json.load(f)
            pats = find_patterns_for_stock(d.get('candles', []))
            for p in pats:
                p['sym'] = sym
                if p['type'] == 'Inverse Head & Shoulders':
                    all_ihs.append(p)
                elif p['type'] == 'Double Bottom (W)':
                    all_w.append(p)
        except Exception:
            pass
            
    print(f'Total IHS found: {len(all_ihs)}')
    print(f'Total Double Bottoms found: {len(all_w)}')
    
    # Sort IHS by volume surge and gain
    all_ihs.sort(key=lambda x: (x['vol_surge'], x['gain_pct']), reverse=True)
    with open('data/alpaca_ihs_results.json', 'w') as f:
        json.dump(all_ihs, f, indent=2)
        
    print('\n--- TOP 5 INVERSE HEAD & SHOULDERS (2026) ---')
    for p in all_ihs[:5]:
        print(f"{p['sym']}: LS={p['ls_date']}({p['ls_price']}) | NL1={p['nl1_date']}({p['nl1_price']}) | Head={p['head_date']}({p['head_price']}) | NL2={p['nl2_date']}({p['nl2_price']}) | RS={p['rs_date']}({p['rs_price']}) | Break={p['break_date']} Cl={p['break_close']} Vol={p['vol_surge']}x | Gain={p['gain_pct']}%")

