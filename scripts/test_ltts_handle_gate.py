import json
import numpy as np

with open('data/ohlcv_3y/LTTS.json') as f:
    raw = json.load(f)

candles = raw['candles']
idx_sig = [i for i, d in enumerate(candles) if d[0].startswith('2024-04-03')][0]

highs = np.array([c[2] for c in candles[:idx_sig+1]])
lows = np.array([c[3] for c in candles[:idx_sig+1]])
closes = np.array([c[4] for c in candles[:idx_sig+1]])
vols = np.array([c[5] for c in candles[:idx_sig+1]])

n = len(closes)
blen = 100
start = n - 1 - blen
bh = np.max(highs[start : n - 1])
bl = np.min(lows[start : n - 1])

# Check when price first entered resistance zone (>= bh * 0.97) prior to breakout
# in the recent 25 bars:
touches = [i for i in range(max(start, n - 25), n - 1) if highs[i] >= bh * 0.970]
print("Recent touches of resistance ceiling (within 3% of bh):", touches)
if touches:
    first_recent_touch = touches[0]
    handle_len = (n - 1) - first_recent_touch
    print(f"First touch was at index {first_recent_touch}, handle length = {handle_len} bars")
else:
    print("No recent touch before breakout bar! Straight V-spike from deep below!")

# Check if low in last 8 bars was near base floor
recent_low = np.min(lows[max(start, n - 10) : n - 1])
floor_dist = (recent_low - bl) / (bh - bl)
print(f"Recent 10-bar low: {recent_low:.1f}, Base floor: {bl:.1f}, Base high: {bh:.1f}")
print(f"Position of recent 10-bar low within base: {floor_dist*100:.1f}% from base bottom")
