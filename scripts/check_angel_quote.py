import sys
sys.path.insert(0, '.')
from backend_py.engine.market_engine import MarketEngine

me = MarketEngine.get_instance()
q = getattr(me, "angel_quotes", {}).get("RELIANCE")
print("Angel quote for RELIANCE:", q)
