import sys, os
sys.path.insert(0, os.path.abspath('.'))
from backend_py.engine.orderflow_engine import orderflow_engine

candles = orderflow_engine.get_session_candles('RELIANCE', interval='5m')
print('Total candles:', len(candles))
for c in candles[-25:]:
    t = str(c.get('date') or c.get('time'))
    print(f"Time: {t[:19]} | O:{c['open']} H:{c['high']} L:{c['low']} C:{c['close']} | Vol: {c['volume']} | Delta: {c.get('delta')}")
