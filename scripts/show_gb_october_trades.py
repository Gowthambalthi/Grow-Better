import json

with open('data/gb_strategy_audit_results.json') as f:
    data = json.load(f)

oct_trades = [t for t in data['original'] if t['date'] >= '2026-10-01']
print(f"Total October 2026 trades logged by GB Original: {len(oct_trades)}")
print(f"{'Symbol':<12} {'Date':<12} {'Return %':<12} {'R-Mult':<10} {'Outcome'}")
print("-" * 55)
for t in oct_trades:
    stat = "WIN" if t['win'] else "LOSS"
    print(f"{t['symbol']:<12} {t['date']:<12} {t['ret']:+6.2f}%      {t['r']:+5.2f}R     {stat}")
