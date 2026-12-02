import json

with open('data/mtf_high_target_swings.json') as f:
    data = json.load(f)

cands = data['candidates']

# Let's inspect some top candidates across Large Caps, Mid Caps, and High RR
print(f"Total candidates: {len(cands)}\n")

# Sort by R:R
cands_by_rr = sorted(cands, key=lambda x: x['rr'], reverse=True)
print("=== TOP 15 BY ASYMMETRIC RISK/REWARD (1:10 to 1:37+) ===")
for c in cands_by_rr[:15]:
    tf_short = "1H" if "1-Hour" in c['stop_tf'] else "4H"
    print(f"{c['symbol']:<12} LTP: Rs {c['ltp']:<8.2f} SL: Rs {c['chosen_stop']:<8.2f} [{tf_short}] (Risk: {c['risk_pct']:.2f}%) -> Target: Rs {c['target_high']:<8.2f} (+{c['upside_pct']:.1f}%) | R:R 1:{c['rr']:.1f}")

# Look for large/midcap notable names
notable = ['TCS', 'INFY', 'TATAELXSI', 'WHIRLPOOL', 'LEMONTREE', 'ITCHOTELS', 'MOBIKWIK', 'PARAGMILK', 'COHANCE', 'CHEMPLASTS', 'PINELABS']
print("\n=== HIGH LIQUIDITY / PROMINENT NAMES ===")
for c in cands:
    if c['symbol'] in notable:
        tf_short = "1H" if "1-Hour" in c['stop_tf'] else "4H"
        print(f"{c['symbol']:<12} LTP: Rs {c['ltp']:<8.2f} SL: Rs {c['chosen_stop']:<8.2f} [{tf_short}] (Risk: {c['risk_pct']:.2f}%) -> Target: Rs {c['target_high']:<8.2f} (+{c['upside_pct']:.1f}%) | R:R 1:{c['rr']:.1f}")
