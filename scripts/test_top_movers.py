import sys
sys.path.insert(0, '.')
from backend_py.engine.market_engine import MarketEngine

me = MarketEngine.get_instance()
tm = me.get_top_movers()
print("Top Movers keys:", tm.keys())
print("Gainers count:", len(tm.get("gainers", [])))
print("Losers count:", len(tm.get("losers", [])))
if tm.get("gainers"):
    print("Top gainer:", tm["gainers"][0])
