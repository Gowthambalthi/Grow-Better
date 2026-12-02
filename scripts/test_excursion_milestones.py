import json
import numpy as np
import pandas as pd

with open('data/breakout_mfe_mae_results.json') as f:
    trades = json.load(f)

df = pd.DataFrame(trades)

print("="*80)
print("          HOW FAR DO BREAKOUTS ACTUALLY GO BEFORE THEY REVERSE?          ")
print("="*80)

total = len(df)
print(f"Total Breakout Trades Analyzed: {total}\n")

print("--- EXCURSION MILESTONES (Maximum Gain reached at any point in trade) ---")
for pct in [1.0, 2.0, 2.5, 3.0, 4.0, 5.0, 7.0, 10.0]:
    cnt = (df['mfe_pct'] >= pct).sum()
    print(f"Trades reaching at least +{pct:>4.1f}% gain : {cnt:>2} / {total} ({cnt/total*100:>5.1f}%)")

print("\n--- R-MULTIPLE MILESTONES ---")
for r in [0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0]:
    cnt = (df['mfe_r'] >= r).sum()
    print(f"Trades reaching at least +{r:>4.2f}R gain : {cnt:>2} / {total} ({cnt/total*100:>5.1f}%)")
