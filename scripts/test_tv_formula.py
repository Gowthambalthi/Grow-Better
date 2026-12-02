import sys, os
sys.path.insert(0, os.path.abspath('.'))
from backend_py.engine.orderflow_engine import orderflow_engine

candles = orderflow_engine.get_session_candles('RELIANCE', interval='5m')
print(f'Total candles: {len(candles)}')
deltas = []
for c in candles:
    vol = c.get('volume', 0)
    h = c.get('high', 0)
    l = c.get('low', 0)
    o = c.get('open', 0)
    cl = c.get('close', 0)
    span = max(0.05, h - l)
    clv = (2.0 * cl - h - l) / span
    body_ratio = (cl - o) / span
    imb = max(-0.95, min(0.95, 0.55 * clv + 0.45 * body_ratio))
    raw_delta = round(vol * imb)
    deltas.append(raw_delta)

print(f'Min delta: {min(deltas):,} | Max delta: {max(deltas):,}')
print('Sample recent deltas in Thousands (K):')
for d in deltas[-10:]:
    print(f'  {d / 1000:+.2f} K')
