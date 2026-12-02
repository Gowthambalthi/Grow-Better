import json

with open('data/pristine_15m_setups.json', 'r') as f:
    setups = json.load(f)

print(f"Total pristine setups: {len(setups)}")

# Filter for setups with >= 4 ceiling tests, vol_surge >= 5x, gain >= 5%
filtered = [
    s for s in setups 
    if s.get('touch_count', 0) >= 4 
    and s.get('vol_surge', 0) >= 5.0 
    and s.get('gain_pct', 0) >= 5.0
]

print(f"High-conviction filtered setups: {len(filtered)}")

# Sort by touch_count * 3 + vol_surge * 0.2 + gain_pct
filtered.sort(key=lambda s: s['touch_count'] * 3 + s['vol_surge'] * 0.2 + s['gain_pct'], reverse=True)

for i, s in enumerate(filtered[:15]):
    sym = s['sym']
    tests = s['touch_count']
    ceil = s['ceil']
    flr = s['flr']
    depth = s['depth_pct']
    bo_time = s['break_time']
    bo_close = s['break_close']
    vol_surge = s['vol_surge']
    retest_low = s.get('retest_low', 'N/A')
    retest_time = s.get('retest_time', 'N/A')
    gain = s['gain_pct']
    print(f"#{i+1:2d}: {sym:<12} | Touches: {tests} | Ceiling: Rs {ceil:<8.2f} (Floor: Rs {flr:<8.2f}, Depth: {depth:.1f}%) | BO: {bo_time} @ Rs {bo_close:<7.2f} (Vol: {vol_surge:5.1f}x) | Retest: {retest_time} Low: Rs {retest_low} | Move: +{gain:.1f}%")
