import json

d = json.load(open('data/swing_trades_results.json'))
candidates = d['current_candidates']
latest = [c for c in candidates if c['bars_ago'] <= 1]
print(f"Total candidates in latest 2 bars: {len(latest)}")

breakouts = [c for c in latest if c['type'] == 'RESISTANCE_BREAKOUT']
bounces = [c for c in latest if c['type'] == 'SUPPORT_BOUNCE']

print(f"\n=================== TOP RESISTANCE BREAKOUTS ({len(breakouts)} found) ===================")
breakouts.sort(key=lambda x: x['vol_mult'], reverse=True)
for c in breakouts[:8]:
    up_pot = ((c['target2'] - c['entry']) / c['entry']) * 100
    print(f"Stock: {c['symbol']:<12} Date: {c['date']} | Entry: Rs {c['entry']:.2f} | SL: Rs {c['stop_loss']:.2f} (-{c['risk_pct']:.1f}%) | Tgt1: Rs {c['target1']:.2f} | Tgt2: Rs {c['target2']:.2f} (+{up_pot:.1f}%) | Vol: {c['vol_mult']:.1f}x")
    print(f"  Setup: {c['details']}")

print(f"\n=================== TOP SUPPORT BOUNCES ({len(bounces)} found) ===================")
bounces.sort(key=lambda x: x['vol_mult'], reverse=True)
for c in bounces[:10]:
    up_pot = ((c['target2'] - c['entry']) / c['entry']) * 100
    print(f"Stock: {c['symbol']:<12} Date: {c['date']} | Entry: Rs {c['entry']:.2f} | SL: Rs {c['stop_loss']:.2f} (-{c['risk_pct']:.1f}%) | Tgt1: Rs {c['target1']:.2f} | Tgt2: Rs {c['target2']:.2f} (+{up_pot:.1f}%) | Vol: {c['vol_mult']:.1f}x")
    print(f"  Setup: {c['details']}")
