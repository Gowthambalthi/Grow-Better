import json
import numpy as np

def test_handle_rules(sym='LTTS', date_str='2024-04-03'):
    with open(f'data/ohlcv_3y/{sym}.json') as f:
        raw = json.load(f)
    candles = raw['candles']
    idx = [i for i, d in enumerate(candles) if d[0].startswith(date_str)][0]
    
    highs = np.array([c[2] for c in candles[:idx+1]])
    lows = np.array([c[3] for c in candles[:idx+1]])
    closes = np.array([c[4] for c in candles[:idx+1]])
    vols = np.array([c[5] for c in candles[:idx+1]])
    n = len(closes)
    
    # Test Multi-Month Base with Handle Length Gate
    for blen in [100, 75, 55, 35]:
        if n < blen + 15: continue
        start = n - 1 - blen
        bh = np.max(highs[start : n - 1])
        bl = np.min(lows[start : n - 1])
        depth = (bh - bl) / bh
        if depth < 0.07 or depth > 0.30: continue
        
        # Check distinct peaks
        distinct_peaks = []
        for i in range(start + 2, n - 3):
            if highs[i] >= bh * 0.980 and highs[i] >= highs[i-1] and highs[i] >= highs[i+1]:
                if len(distinct_peaks) == 0 or (i - distinct_peaks[-1] >= 6):
                    distinct_peaks.append(i)
        
        if len(distinct_peaks) >= 2 and (distinct_peaks[-1] - distinct_peaks[0] >= 12):
            cur_c = closes[-1]
            prev_c = closes[-2]
            if cur_c > bh and prev_c <= bh * 1.008:
                # NEW HANDLE LENGTH GATE:
                # 1. Price must not have been in lower half of base within last 8 bars
                recent_min_low = np.min(lows[max(start, n - 9) : n - 1])
                mid_base = bl + 0.50 * (bh - bl)
                if recent_min_low < mid_base:
                    print(f"[{sym}] Base len {blen}: REJECTED as V-spike! Recent low {recent_min_low:.1f} < mid-base {mid_base:.1f}")
                    continue
                
                # 2. Must have consolidated in upper 12% of ceiling for at least 5 bars (handle length >= 5)
                upper_zone = bh * 0.88
                handle_bars = sum(1 for i in range(max(start, n - 15), n - 1) if lows[i] >= upper_zone)
                
                # First touch of resistance ceiling (within 3% of bh) must be at least 5 bars ago
                touches_near_bh = [i for i in range(max(start, n - 20), n - 1) if highs[i] >= bh * 0.970]
                if not touches_near_bh or (n - 1 - touches_near_bh[0] < 5):
                    h_len = (n - 1 - touches_near_bh[0]) if touches_near_bh else 0
                    print(f"[{sym}] Base len {blen}: REJECTED! Handle length {h_len} < 5 bars (handle too short)!")
                    continue
                
                print(f"[{sym}] Base len {blen}: ACCEPTED! Handle length = {n - 1 - touches_near_bh[0]} bars")

test_handle_rules('LTTS', '2024-04-03')
