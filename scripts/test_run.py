import json
import glob
import time
import sys
from fast_alpaca_detector import find_patterns_for_stock

files = glob.glob('data/ohlcv_3y/*.json')[:50]
t0 = time.time()
count = 0
for i, f in enumerate(files):
    with open(f) as fp:
        d = json.load(fp)
    pats = find_patterns_for_stock(d.get('candles', []))
    count += len(pats)
    if (i + 1) % 10 == 0:
        print(f'Processed {i+1} files in {time.time()-t0:.2f}s...', flush=True)

print(f'Done! Processed 50 files in {time.time()-t0:.2f}s, found {count} patterns.', flush=True)
