import json

with open('data/swing_active_signals.json') as f:
    d = json.load(f)

signals = d['signals']

for s in signals:
    # Composite score prioritizing Relative Strength, Volume Expansion, and lower risk %
    s['composite_score'] = (s['rs_score'] * s['vol_mult']) / s['risk_pct']

signals.sort(key=lambda x: x['composite_score'], reverse=True)

print("=== TOP 6 HIGH-CONVICTION SWING CALLS FOR TOMORROW ===")
for i, s in enumerate(signals[:6], 1):
    print(f"\n#{i}. {s['symbol']} ({s['setup']})")
    print(f"   Buy Range   : Rs {s['entry']:.2f} (or at open)")
    print(f"   Stop Loss   : Rs {s['stop_loss']:.2f} (-{s['risk_pct']}%) [1.5x ATR buffer]")
    print(f"   Target 1    : Rs {s['target1']:.2f} (+{s['t1_gain_pct']}%) [Book 50%, Move SL to Entry]")
    print(f"   Target 2    : Rs {s['target2']:.2f} (+{s['t2_gain_pct']}%) [Swing runner target]")
    print(f"   Hold Time   : 7 to 14 Trading Days")
    print(f"   RS vs Nifty : +{s['rs_score']}% (Massive outperformance)")
    print(f"   Volume Surge: {s['vol_mult']}x 20d average")
    print(f"   Sized Qty   : {s['suggested_qty']} shares (Capital: Rs {s['capital_req']:,.2f} for Rs 10,000 risk)")
