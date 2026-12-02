"""
scripts/show_study_summary.py
Examines hold duration effect: 5d, 7d, 10d, 14d, 21d
"""
import json
import numpy as np

with open('data/swing_edge_study.json') as f:
    d = json.load(f)

print("Key takeaways from the edge study:")
for row in d:
    if 'Fixed 10-Day Hold' in row['model'] or 'Fixed 2.0R Target' in row['model']:
        print(f"{row['filter']:<40} | {row['model']:<20} | PF: {str(row['profit_factor']):<5} | AvgNetR: {row['avg_r']:>+6.3f}R | Return: {row['avg_ret_pct']:>+5.2f}%")
