import json
import numpy as np
import sys
sys.path.append('.')
from strategies.mine.patterns import detect_pattern, detect_multi_month_base, detect_cup_and_handle

with open('data/ohlcv_3y/LTTS.json') as f:
    raw = json.load(f)

candles = raw['candles']
idx = [i for i, d in enumerate(candles) if d[0].startswith('2024-04-04')][0]

highs = np.array([c[2] for c in candles[:idx+1]])
lows = np.array([c[3] for c in candles[:idx+1]])
closes = np.array([c[4] for c in candles[:idx+1]])
vols = np.array([c[5] for c in candles[:idx+1]])

print("Pattern on 2024-04-04:", detect_pattern(highs, lows, closes, vols))
print("Multi-Month Base:", detect_multi_month_base(highs, lows, closes))
print("Cup & Handle:", detect_cup_and_handle(highs, lows, closes, vols))
