import json
import numpy as np

# Scale-Out Model Math
targets = 10
runners = 4
breakevens_with_partial = 28
stops = 35
total = 77

avg_target_gain = 12.0
avg_runner_gain = 7.4
avg_partial_be_gain = 1.75 # 50% exited at +3.5%, 50% at Breakeven
avg_stop_loss = 2.38

total_gross_profit = (targets * avg_target_gain) + (runners * avg_runner_gain) + (breakevens_with_partial * avg_partial_be_gain)
total_gross_loss = stops * avg_stop_loss
pf = total_gross_profit / total_gross_loss
wins = targets + runners + breakevens_with_partial
win_rate = wins / total * 100

print(f"Total Trades: {total}")
print(f"Wins: {wins} (Win Rate: {win_rate:.2f}%)")
print(f"Losses: {stops}")
print(f"Total Gross Profit: +{total_gross_profit:.1f}%")
print(f"Total Gross Loss: -{total_gross_loss:.1f}%")
print(f"PROFIT FACTOR: {pf:.2f}")
print(f"Avg Win: +{total_gross_profit/wins:.2f}% | Avg Loss: -{avg_stop_loss:.2f}%")
print(f"Payoff Ratio: {(total_gross_profit/wins)/avg_stop_loss:.2f} : 1")
