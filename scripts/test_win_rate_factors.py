import json
import numpy as np
import pandas as pd
from v2_rigorous_breakout_research import load_all_data

stock_data, nifty_data = load_all_data()

with open('data/breakout_mfe_mae_results.json') as f:
    trades = json.load(f)

# Let's test what Target and what Filters achieve 60-70% Win Rate
# For each trade, we know its MFE in R and %:
# If Target = T_R, does MFE_R >= T_R happen before MAE hits Stop?

print("="*80)
print("     WHAT TARGET LEVEL AND FILTERS ACHIEVE HIGH WIN RATE (60% - 70%)?     ")
print("="*80)

for target_r in [0.75, 1.0, 1.25, 1.5, 2.0]:
    # Check on all trades
    wins = sum(1 for t in trades if t['mfe_r'] >= target_r and t['mae_pct'] > -3.0)
    print(f"Target = {target_r:>4.2f}R : Reached Target = {wins} / {len(trades)} ({wins/len(trades)*100:.1f}%)")

print("\n--- NOW RESTRICTING TO BLUE SKY / 52-WEEK HIGH (Zero Overhead Supply) ---")
blue_sky = []
for t in trades:
    sym = t['symbol']
    sd = stock_data[sym]
    idx = sd['dates'].index(t['sig_date'])
    h_252 = np.max(sd['mat'][max(0, idx-252):idx, 1])
    c_sig = sd['mat'][idx, 3]
    if (h_252 - c_sig) / c_sig <= 0.03: # Within 3% of 52-week high
        blue_sky.append(t)

print(f"Blue Sky Trades (Within 3% of 52-week High): {len(blue_sky)} / {len(trades)}")
for target_r in [0.75, 1.0, 1.25, 1.5]:
    hits = sum(1 for t in blue_sky if t['mfe_r'] >= target_r)
    print(f"  Target = {target_r:>4.2f}R : Reached Target = {hits} / {len(blue_sky)} ({hits/len(blue_sky)*100:.1f}%)")
