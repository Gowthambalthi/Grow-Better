import json
import numpy as np

with open('data/version_c_losses.json') as f:
    losses = json.load(f)

def test_trade_handle(trade):
    sym = trade['sym']
    entry_date = trade['entry_date']
    try:
        with open(f'data/ohlcv_3y/{sym}.json') as f:
            raw = json.load(f)
    except Exception:
        return 'FILE_NOT_FOUND'
    
    candles = raw['candles']
    # Entry date was next day after signal bar, or signal bar
    idx = None
    for i, c in enumerate(candles):
        if c[0].startswith(entry_date):
            idx = i - 1 # Signal bar is the previous bar
            break
    if idx is None or idx < 70:
        return 'SIGNAL_NOT_FOUND'
    
    highs = np.array([c[2] for c in candles[:idx+1]])
    lows = np.array([c[3] for c in candles[:idx+1]])
    closes = np.array([c[4] for c in candles[:idx+1]])
    vols = np.array([c[5] for c in candles[:idx+1]])
    n = len(closes)
    
    # Check base
    base_rejection = None
    for blen in [100, 75, 55, 35]:
        if n < blen + 15: continue
        start = n - 1 - blen
        bh = np.max(highs[start : n - 1])
        bl = np.min(lows[start : n - 1])
        depth = (bh - bl) / bh
        if depth < 0.07 or depth > 0.30: continue
        
        distinct_peaks = []
        for i in range(start + 2, n - 3):
            if highs[i] >= bh * 0.980 and highs[i] >= highs[i-1] and highs[i] >= highs[i+1]:
                if len(distinct_peaks) == 0 or (i - distinct_peaks[-1] >= 6):
                    distinct_peaks.append(i)
        
        if len(distinct_peaks) >= 2 and (distinct_peaks[-1] - distinct_peaks[0] >= 12):
            cur_c = closes[-1]
            prev_c = closes[-2]
            if cur_c > bh and prev_c <= bh * 1.008:
                # Check V-spike gate
                recent_min_low = np.min(lows[max(start, n - 9) : n - 1])
                mid_base = bl + 0.50 * (bh - bl)
                if recent_min_low < mid_base:
                    base_rejection = f"V-SPIKE (recent low {recent_min_low:.1f} < mid-base {mid_base:.1f})"
                    continue
                
                # Check Handle Length gate
                touches_near_bh = [i for i in range(max(start, n - 20), n - 1) if highs[i] >= bh * 0.970]
                if not touches_near_bh or (n - 1 - touches_near_bh[0] < 5):
                    h_len = (n - 1 - touches_near_bh[0]) if touches_near_bh else 0
                    base_rejection = f"HANDLE TOO SHORT (len={h_len} < 5 bars)"
                    continue
                
                return f"ACCEPTED (Handle len={n - 1 - touches_near_bh[0]})"
                
    return base_rejection or "NO_SIGNAL"

print("Evaluating first 15 version C losses:")
for t in losses[:15]:
    res = test_trade_handle(t)
    print(f"{t['sym']:12} | {t['entry_date']:12} | {t['pnl_pct']:6.2f}% | Result: {res}")
