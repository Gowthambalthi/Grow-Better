import json
import pandas as pd

with open('data/top_weekly_swing_calls.json') as f:
    calls = json.load(f)

rows = []
for c in calls:
    rows.append({
        'Symbol': c['symbol'],
        'Setup': c['engine'],
        'Score': f"{c['score']}/10",
        'Action': 'BUY',
        'Entry_LTP': c['ltp'],
        'Stop_Loss': c['sl'],
        'Risk_Pct': f"{c['risk_pct']}%",
        'Target_1_8Pct': c['target1'],
        'Target_2_Runner': c['runner'],
        'Risk_Reward': c['rr'],
        '20D_Return': f"+{c['ret20']}%"
    })

df = pd.DataFrame(rows)
df.to_csv('data/active_weekly_order_basket.csv', index=False)
print("Saved data/active_weekly_order_basket.csv successfully.")
