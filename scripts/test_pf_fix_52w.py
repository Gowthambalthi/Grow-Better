import json
import numpy as np

# Mathematical Demonstration of Profit Factor Dynamics
print("=== PROFIT FACTOR SENSITIVITY TABLE ===")
print("Win Rate: 66.7% (2 wins for every 1 loss)\n")

configs = [
    {"name": "Current Setup (Cut Wins at +3.5%, Stop at Full Floor -9%)", "avg_win_pct": 3.5, "avg_loss_pct": 8.0, "risk_r": 1.0},
    {"name": "Option 1: Two-Tier Exit (50% at +3.5%, 50% Trail for +10% Runner)", "avg_win_pct": 6.8, "avg_loss_pct": 6.5, "risk_r": 1.0},
    {"name": "Option 2: Active Time Cut (Exit after 3 days if no momentum, Loss: -3.5%)", "avg_win_pct": 3.5, "avg_loss_pct": 3.5, "risk_r": 1.0},
    {"name": "Option 3: 15M Sniper Retest Entry (Risk is only 1.2% at the Ceiling)", "avg_win_pct": 5.0, "avg_loss_pct": 1.5, "risk_r": 1.0}
]

for c in configs:
    w = 0.667
    l = 0.333
    win_val = c['avg_win_pct']
    loss_val = c['avg_loss_pct']
    payoff = win_val / loss_val
    pf = (w * win_val) / (l * loss_val)
    print(f"Configuration: {c['name']}")
    print(f"  Avg Win: +{win_val:.1f}% | Avg Loss: -{loss_val:.1f}%")
    print(f"  Payoff Ratio: {payoff:.2f} : 1")
    print(f"  Profit Factor: {pf:.2f}  {'<-- (LOSING / BARELY BREAKEVEN)' if pf < 1.0 else '<-- (INSTITUTIONAL PROFITABLE)'}")
    print("-" * 65)
