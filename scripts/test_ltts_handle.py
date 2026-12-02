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
depth = (bh - bl) / bh

print(f"Base High: {bh:.1f}, Base Low: {bl:.1f}, Depth: {depth*100:.1f}%")

# Check where the price was in the last 15 bars
print("\nPrior 15 bars before breakout:")
upper_threshold = bh - 0.40 * (bh - bl) # Upper 40% of base
print(f"Upper 40% threshold: {upper_threshold:.1f}")

handle_bars = 0
for i in range(n - 2, start, -1):
    if lows[i] >= upper_threshold:
        handle_bars += 1
    else:
        break

print(f"Consecutive bars in upper 40% before breakout: {handle_bars}")

# Also check minimum low in last 8 bars
min_low_8 = np.min(lows[n - 9 : n - 1])
print(f"Min low in last 8 bars: {min_low_8:.1f} (Bottom percentile: {(bh - min_low_8)/(bh - bl)*100:.1f}%)")
