import json
import numpy as np
import pandas as pd

with open('data/breakout_mfe_mae_results.json') as f:
    trades = json.load(f)

df = pd.DataFrame(trades)

print("="*90)
print("             BREAKOUT PERFORMANCE DECOMPOSITION (MFE / MAE)             ")
print("="*90)

# 1. Overall Category Breakdown
print("\n1. OVERALL 4-TIER BREAKOUT TAXONOMY (Total: %d trades)" % len(df))
print("-" * 88)
print(f"{'Category':<24} | {'Count':<6} | {'Pct':<7} | {'Avg MFE %':<10} | {'Avg MAE %':<10} | {'Avg MFE (R)':<11} | {'Avg PnL %':<10}")
print("-" * 88)

for cat in ['Exceptional', 'Successful', 'Valid but Later Failed', 'Immediate Failure']:
    sub = df[df['category'] == cat]
    cnt = len(sub)
    pct = cnt / len(df) * 100
    avg_mfe = sub['mfe_pct'].mean() if cnt > 0 else 0
    avg_mae = sub['mae_pct'].mean() if cnt > 0 else 0
    avg_mfe_r = sub['mfe_r'].mean() if cnt > 0 else 0
    avg_pnl = sub['net_pnl'].mean() * 100 if cnt > 0 else 0
    print(f"{cat:<24} | {cnt:<6} | {pct:>5.1f}% | {avg_mfe:>+8.2f}% | {avg_mae:>+8.2f}% | {avg_mfe_r:>+9.2f}R | {avg_pnl:>+8.2f}%")

print("-" * 88)

# True Signal Quality
valid_breakouts = df[df['category'].isin(['Exceptional', 'Successful', 'Valid but Later Failed'])]
valid_pct = len(valid_breakouts) / len(df) * 100
print(f"\n>> TRUE BREAKOUT DIRECTIONAL EDGE (MFE >= +1.0R / +2.5% MFE): {valid_pct:.1f}% ({len(valid_breakouts)}/{len(df)})")
print(f">> IMMEDIATE FAILURES / BULL TRAPS (MFE < 1.0R): {100 - valid_pct:.1f}% ({len(df) - len(valid_breakouts)}/{len(df)})")

# 2. In-Sample vs Out-of-Sample Breakdown
print("\n" + "="*90)
print("2. IN-SAMPLE (Train 2023-2025) vs OUT-OF-SAMPLE (Holdout 2025-2026)")
print("="*90)

for split_name, is_oos in [('In-Sample (Train 2023-2025)', False), ('Out-of-Sample (Holdout 2025-2026)', True)]:
    sub_split = df[df['is_oos'] == is_oos]
    print(f"\n--- {split_name} (Total: {len(sub_split)} trades) ---")
    for cat in ['Exceptional', 'Successful', 'Valid but Later Failed', 'Immediate Failure']:
        sub = sub_split[sub_split['category'] == cat]
        cnt = len(sub)
        pct = cnt / len(sub_split) * 100 if len(sub_split) > 0 else 0
        avg_mfe = sub['mfe_pct'].mean() if cnt > 0 else 0
        avg_mae = sub['mae_pct'].mean() if cnt > 0 else 0
        avg_mfe_r = sub['mfe_r'].mean() if cnt > 0 else 0
        avg_pnl = sub['net_pnl'].mean() * 100 if cnt > 0 else 0
        print(f"  {cat:<23} | {cnt:<4} ({pct:>4.1f}%) | MFE: {avg_mfe:>+6.2f}% ({avg_mfe_r:>+5.2f}R) | MAE: {avg_mae:>+6.2f}% | Net PnL: {avg_pnl:>+6.2f}%")

# 3. Forward Excursions (5-Day and 10-Day)
print("\n" + "="*90)
print("3. FORWARD EXCURSION STATS (MFE vs MAE across 5-Day and 10-Day Windows)")
print("="*90)
print(f"5-Day Window  -> Mean MFE: {df['fwd_mfe_pct_5d'].mean():+.2f}% ({df['fwd_mfe_r_5d'].mean():+.2f}R) | Mean MAE: {df['fwd_mae_pct_5d'].mean():+.2f}% ({df['fwd_mae_r_5d'].mean():+.2f}R)")
e_ratio_5d = df['fwd_mfe_r_5d'].mean() / abs(df['fwd_mae_r_5d'].mean()) if df['fwd_mae_r_5d'].mean() != 0 else 0
print(f"5-Day Edge Ratio (E-Ratio): {e_ratio_5d:.2f}")

print(f"10-Day Window -> Mean MFE: {df['fwd_mfe_r_10d'].mean():+.2f}R | Mean MAE: {df['fwd_mae_r_10d'].mean():+.2f}R")
e_ratio_10d = df['fwd_mfe_r_10d'].mean() / abs(df['fwd_mae_r_10d'].mean()) if df['fwd_mae_r_10d'].mean() != 0 else 0
print(f"10-Day Edge Ratio (E-Ratio): {e_ratio_10d:.2f}")

# 4. Detailed 2026 Out-of-Sample Calls Breakdown
print("\n" + "="*90)
print("4. DETAILED 2026 OUT-OF-SAMPLE CALLS AUDIT (MFE / MAE DECOMPOSITION)")
print("="*90)
oos_2026 = df[(df['is_oos'] == True) & (df['entry_date'] >= '2026-01-01')].sort_values('entry_date')

print(f"{'Stock':<11} | {'Entry Date':<10} | {'Entry P':<9} | {'MFE %':<7} | {'MFE R':<7} | {'MAE %':<7} | {'MAE R':<7} | {'Net PnL':<8} | {'Exit Reason':<20} | {'Category'}")
print("-" * 120)

for _, r in oos_2026.iterrows():
    pnl_str = f"{r['net_pnl']*100:>+5.2f}%"
    mfe_str = f"{r['mfe_pct']:>+5.2f}%"
    mfe_r_str = f"{r['mfe_r']:>+5.2f}R"
    mae_str = f"{r['mae_pct']:>+5.2f}%"
    mae_r_str = f"{r['mae_r']:>+5.2f}R"
    print(f"{r['symbol']:<11} | {r['entry_date']:<10} | {r['entry_p']:>9.2f} | {mfe_str:<7} | {mfe_r_str:<7} | {mae_str:<7} | {mae_r_str:<7} | {pnl_str:<8} | {r['exit_reason']:<20} | {r['category']}")
