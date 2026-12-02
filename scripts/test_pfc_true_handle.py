import json
import numpy as np
from test_true_handle_clean import detect_cup_and_handle_true_handle

with open("data/ohlcv_3y/PFC.json") as fp:
    candles = json.load(fp)['candles']
idx = [i for i, c in enumerate(candles) if c[0].startswith('2024-05-24')][0]
highs = np.array([c[2] for c in candles[:idx+1]])
lows = np.array([c[3] for c in candles[:idx+1]])
closes = np.array([c[4] for c in candles[:idx+1]])
vols = np.array([c[5] for c in candles[:idx+1]])

print("PFC with true handle check:", detect_cup_and_handle_true_handle(highs, lows, closes, vols))
