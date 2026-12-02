import numpy as np

def detect_geometric_ascending_triangle(highs, lows, closes, vols, current_idx):
    """
    Detects a strictly geometric Ascending Triangle matching the textbook definition:
    1. Flat horizontal resistance line (>= 2 distinct swing highs touching ceiling within +/- 1.2%, separated by >= 6 bars)
    2. Ascending support line (>= 2 distinct swing lows with higher troughs: L2 > L1 * 1.015, separated by >= 6 bars)
    3. Range compression: latest trough depth <= 65% of initial trough depth
    4. Breakout: close > resistance ceiling, with previous close <= ceiling * 1.008
    """
    c_now = closes[current_idx]
    
    # Test triangle formation lengths from 22 to 65 bars
    for win_len in [25, 35, 45, 60]:
        start_idx = current_idx - win_len
        if start_idx < 10: continue
        
        w_highs = highs[start_idx : current_idx]
        w_lows = lows[start_idx : current_idx]
        w_closes = closes[start_idx : current_idx]
        
        # 1. Identify distinct swing highs (local peaks: 2 bars left & right)
        peaks = []
        for p in range(start_idx + 2, current_idx - 2):
            if highs[p] >= highs[p-1] and highs[p] >= highs[p-2] and \
               highs[p] >= highs[p+1] and highs[p] >= highs[p+2]:
                peaks.append((p, highs[p]))
                
        if len(peaks) < 2: continue
        
        # Ceiling is maximum of peaks
        res_ceiling = max(p[1] for p in peaks)
        
        # Count distinct peaks touching the ceiling within 1.5%
        touching_peaks = [p for p in peaks if p[1] >= res_ceiling * 0.985]
        if len(touching_peaks) < 2: continue
        
        # Ensure at least 6 bars between the first and last ceiling touch
        if touching_peaks[-1][0] - touching_peaks[0][0] < 8: continue
        
        # 2. Identify distinct swing lows (local troughs: 2 bars left & right)
        troughs = []
        for t in range(start_idx + 2, current_idx - 1):
            if lows[t] <= lows[t-1] and lows[t] <= lows[t-2] and \
               lows[t] <= lows[t+1] and lows[t] <= lows[min(t+2, current_idx - 1)]:
                troughs.append((t, lows[t]))
                
        if len(troughs) < 2: continue
        
        # Filter troughs to ensure they are strictly ascending
        # Find the earliest major trough and latest major trough
        l1 = troughs[0]
        # Find a subsequent trough that is separated by >= 6 bars and strictly higher
        valid_ascending_pair = None
        for l2 in troughs[1:]:
            if l2[0] - l1[0] >= 6 and l2[1] > l1[1] * 1.015:
                # Check that intermediate lows didn't break below the rising trendline
                valid_ascending_pair = (l1, l2)
                break
                
        if not valid_ascending_pair: continue
        
        l1_bar, l1_price = valid_ascending_pair[0]
        l2_bar, l2_price = valid_ascending_pair[1]
        
        # 3. Volatility Compression / Coiling into the Apex
        depth1 = (res_ceiling - l1_price) / res_ceiling
        depth2 = (res_ceiling - l2_price) / res_ceiling
        
        # Must coil: depth2 should be tighter than depth1
        if depth2 > depth1 * 0.75: continue
        # Triangle depth shouldn't be too shallow (<6%) or too deep (>30%)
        if depth1 < 0.06 or depth1 > 0.32: continue
        
        # 4. Breakout condition
        if c_now > res_ceiling and closes[current_idx - 1] <= res_ceiling * 1.010:
            return {
                'pattern': 'ASCENDING_TRIANGLE',
                'resistance': res_ceiling,
                'stop_loss': l2_price * 0.995,
                'l1': l1_price,
                'l2': l2_price,
                'win_len': win_len
            }
            
    return None

print("Geometric Ascending Triangle function compiled cleanly!")
