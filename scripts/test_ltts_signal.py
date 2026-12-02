import json
import numpy as np
import sys, os
sys.path.insert(0, os.path.abspath('.'))

with open('data/ohlcv_3y/LTTS.json') as f:
    raw = json.load(f)

candles = raw['candles']
# Find 2024-04-03 (the signal day)
idx_sig = [i for i, d in enumerate(candles) if d[0].startswith('2024-04-03')][0]
print("Signal bar index:", idx_sig, candles[idx_sig][0])

from strategies.mine.patterns import detect_pattern, detect_multi_month_base, detect_cup_and_handle

highs = np.array([c[2] for c in candles[:idx_sig+1]])
lows = np.array([c[3] for c in candles[:idx_sig+1]])
closes = np.array([c[4] for c in candles[:idx_sig+1]])
vols = np.array([c[5] for c in candles[:idx_sig+1]])

print("Pattern on 2024-04-03 in strategies/mine/patterns.py:", detect_pattern(highs, lows, closes, vols))
print("Multi-Month Base:", detect_multi_month_base(highs, lows, closes))
print("Cup & Handle:", detect_cup_and_handle(highs, lows, closes, vols))
