import sys, os
sys.path.insert(0, os.path.abspath('.'))

from backend_py.engine.market_engine import MarketEngine
engine = MarketEngine.get_instance()
tm = engine.get_top_movers('all')
gainers = tm.get('gainers', [])[:6]
print("Top Gainers:")
for idx, g in enumerate(gainers, 1):
    print(f"#{idx} {g['symbol']} ₹{g['lastPrice']} +{g['pChange']}% +₹{g.get('change', 0)} ({g.get('sector', '')})")

tmt = engine.get_top_movers_timeframe('daily')
print("\nTop movers timeframe movers:")
for idx, g in enumerate(tmt.get('movers', [])[:6], 1):
    print(f"#{idx} {g['symbol']} ₹{g['lastPrice']} +{g['pChange']}% +₹{g.get('change', 0)}")
