import json, sys, os
sys.path.insert(0, os.path.abspath('.'))
import numpy as np

# Let's inspect ASTRAZEN on 2025-11-04 (signal on 2025-11-03)
with open("data/ohlcv_3y/ASTRAZEN.json") as fp:
    candles = json.load(fp)['candles']

idx = [i for i, c in enumerate(candles) if c[0].startswith('2025-11-03')][0]
print(f"ASTRAZEN signal bar index {idx}: date={candles[idx][0]}, close={candles[idx][4]}")

highs = np.array([c[2] for c in candles[:idx+1]])
lows = np.array([c[3] for c in candles[:idx+1]])
closes = np.array([c[4] for c in candles[:idx+1]])
vols = np.array([c[5] for c in candles[:idx+1]])

# Let's see what detect_cup_and_handle did on ASTRAZEN
from strategies.mine.patterns import detect_cup_and_handle

res = detect_cup_and_handle(highs, lows, closes, vols)
print("ASTRAZEN detection result:", res)
