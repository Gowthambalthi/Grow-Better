import sys
sys.path.insert(0, '.')
import json
from backend_py.engine.orderflow_engine import orderflow_engine

y = orderflow_engine._fetch_yahoo_candles("RELIANCE", interval="5minute")
print(f"Yahoo candles count: {len(y) if y else 0}")
if y:
    enriched = orderflow_engine._enrich_candles_with_orderflow("RELIANCE", y)
    print("Enriched sample candle keys:", list(enriched[-1].keys()))
    print("Enriched sample candle:", {k: enriched[-1].get(k) for k in ['date', 'time', 'timestamp', 'open', 'close', 'delta', 'cvd']})
    print("priceRows length:", len(enriched[-1].get('priceRows', [])))
    if enriched[-1].get('priceRows'):
        print("Sample priceRow:", enriched[-1]['priceRows'][0])
