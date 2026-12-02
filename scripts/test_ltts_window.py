import json
import numpy as np

with open('data/ohlcv_3y/LTTS.json') as f:
    raw = json.load(f)

candles = raw['candles']
idx_sig = [i for i, d in enumerate(candles) if d[0].startswith('2024-04-03')][0]

for k in range(idx_sig - 50, idx_sig + 1, 5):
    d = candles[k]
    print(f"Index {k} ({d[0][:10]}): Close={d[4]:.1f}, High={d[2]:.1f}, Low={d[3]:.1f}")
