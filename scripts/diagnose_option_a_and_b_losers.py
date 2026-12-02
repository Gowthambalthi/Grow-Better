"""
scripts/diagnose_option_a_and_b_losers.py
-----------------------------------------
Detailed diagnostic on losing trades of Option A and Option B:
- Entry extension (distance above 20 EMA, ATR distance above ceiling)
- Volume pattern on the final pullback (dry-up vs distribution)
- Squeeze width and depth
- Overhead resistance / RS status
"""

import os, json, sys
sys.path.append(os.getcwd())
import numpy as np
import pandas as pd

with open("data/option_a_trades.json") as f: trades_a = json.load(f)
with open("data/option_b_trades.json") as f: trades_b = json.load(f)

losses_a = [t for t in trades_a if not t['win']]
losses_b = [t for t in trades_b if not t['win']]

print(f"Total Option A Losers: {len(losses_a)} / {len(trades_a)} ({len(losses_a)/len(trades_a)*100:.1f}%)")
print(f"Total Option B Losers: {len(losses_b)} / {len(trades_b)} ({len(losses_b)/len(trades_b)*100:.1f}%)")

# Exit reasons breakdown
reasons_a = pd.Series([t['exit_reason'] for t in losses_a]).value_counts()
reasons_b = pd.Series([t['exit_reason'] for t in losses_b]).value_counts()

print("\n--- Option A Losers by Exit Reason ---")
print(reasons_a)

print("\n--- Option B Losers by Exit Reason ---")
print(reasons_b)
