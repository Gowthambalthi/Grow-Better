"""
scripts/extract_textbook_ascending_triangles.py
-----------------------------------------------
Extracts textbook real-world Ascending Triangle case studies from our NSE 3Y dataset:
- Ceiling price and dates of resistance touches
- Higher swing low prices and dates
- Contraction measurements
- Volume signature across rallies vs pullbacks
- Breakout burst candle and subsequent performance
"""

import os, json, sys
sys.path.append(os.getcwd())
import numpy as np
import pandas as pd

with open("data/ascending_triangle_deep_study.json") as f: data = json.load(f)
df = pd.DataFrame(data)

# Filter for the highest-quality textbook winning ascending triangles
# Criteria: is_big_winner=True, r_touches >= 2, s_lows_count >= 3, prior_gain >= 25%, rs_60 >= 10%
clean = df[
    (df['is_big_winner'] == True) &
    (df['r_touches'] >= 2) &
    (df['s_lows_count'] >= 3) &
    (df['prior_gain_pct'] >= 25.0) &
    (df['rs_60'] >= 10.0) &
    (df['bo_vol_mult'] >= 1.5) &
    (df['max_gain_pct'] >= 18.0)
].sort_values(by='max_gain_pct', ascending=False)

print(f"Total High-Conviction Textbook Case Studies: {len(clean)}")
print("\nTop 8 Textbook Ascending Triangle Bursts:")
top8 = clean[['sym', 'date', 'ceil', 'depth_pct', 'duration_bars', 'r_touches', 's_lows_count', 'contraction_ratio', 'prior_gain_pct', 'bo_vol_mult', 'max_gain_pct']].head(8)
print(top8.to_string(index=False))

with open("data/top_textbook_ascending_triangles.json", "w") as f:
    json.dump(top8.to_dict(orient='records'), f, indent=2)
