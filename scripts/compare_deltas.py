import sys
sys.path.insert(0, '.')
from backend_py.engine.orderflow_engine import orderflow_engine

clean = "RELIANCE"
candles = orderflow_engine.get_session_candles(clean, interval="5minute")
deltas_resp = orderflow_engine.get_deltas(clean, interval=300000)
footprint_resp = orderflow_engine.get_footprint(clean, interval=300000)

print(f"Candles count: {len(candles)}")
print(f"Deltas count: {len(deltas_resp.get('deltas', []))}")
print(f"Footprint count: {len(footprint_resp.get('candles', []))}")

# Check the last 10 candles
for i in range(-10, 0):
    c = candles[i]
    d = deltas_resp['deltas'][i]
    f = footprint_resp['candles'][i]
    print(f"Time: {c.get('date') or c.get('time')} | Candle Δ: {c.get('delta')} | Deltas API Δ: {d.get('delta')} | Footprint API Δ: {f.get('delta')} | Vol: {c.get('volume')}")
