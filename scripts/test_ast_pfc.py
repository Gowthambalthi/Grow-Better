import json
import numpy as np
from refined_ch_code import detect_cup_and_handle

# Test ASTRAZEN
with open("data/ohlcv_3y/ASTRAZEN.json") as fp: candles = json.load(fp)['candles']
idx = [i for i, c in enumerate(candles) if c[0].startswith('2025-11-03')][0]
h = np.array([c[2] for c in candles[:idx+1]])
l = np.array([c[3] for c in candles[:idx+1]])
c = np.array([c[4] for c in candles[:idx+1]])
v = np.array([c[5] for c in candles[:idx+1]])
print("ASTRAZEN on 2025-11-03:", detect_cup_and_handle(h, l, c, v))

# Test PFC
with open("data/ohlcv_3y/PFC.json") as fp: candles = json.load(fp)['candles']
idx = [i for i, c in enumerate(candles) if c[0].startswith('2024-05-24')][0]
h = np.array([c[2] for c in candles[:idx+1]])
l = np.array([c[3] for c in candles[:idx+1]])
c = np.array([c[4] for c in candles[:idx+1]])
v = np.array([c[5] for c in candles[:idx+1]])
print("PFC on 2024-05-24:", detect_cup_and_handle(h, l, c, v))
