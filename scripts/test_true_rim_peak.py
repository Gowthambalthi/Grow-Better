import json
import numpy as np

with open("data/ohlcv_3y/ASTRAZEN.json") as fp:
    candles = json.load(fp)['candles']

idx = [i for i, c in enumerate(candles) if c[0].startswith('2025-11-03')][0]
highs = np.array([c[2] for c in candles[:idx+1]])
lows = np.array([c[3] for c in candles[:idx+1]])
closes = np.array([c[4] for c in candles[:idx+1]])
vols = np.array([c[5] for c in candles[:idx+1]])
n = len(closes)

# In ASTRAZEN:
# Between cup start and n-1:
# The TRUE right rim peak is the highest high before candle n-1:
# Let's see: in the last 25 bars before n-1:
# What is the highest high?
true_r_idx = int(np.argmax(highs[n - 25 : n - 1])) + (n - 25)
print(f"Highest high before breakout bar (Index {n-1}):")
print(f"Found at Index {true_r_idx} ({candles[true_r_idx][0][:10]}): High = {highs[true_r_idx]}")
handle_len = (n - 1) - true_r_idx
print(f"Actual Handle Duration from true Right Rim Peak: {handle_len} bars!")
