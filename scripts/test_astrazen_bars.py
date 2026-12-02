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
# Breakout bar is n-1 (index 527, 2025-11-03)
# Let's inspect the highs and closes in the 5 bars before breakout:
print("Prior 5 bars before breakout on 2025-11-03:")
for k in range(n - 6, n):
    d = candles[k]
    print(f"Index {k} ({d[0][:10]}): O={d[1]} H={d[2]} L={d[3]} C={d[4]}")
