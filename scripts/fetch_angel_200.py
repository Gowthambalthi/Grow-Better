import time
from backend_py.engine.angel_engine import angel_engine
from backend_py.engine.market_engine import MarketEngine

me = MarketEngine.get_instance()
syms = list(me.universe_stocks)[:200]

t0 = time.time()
quotes = angel_engine.get_quotes(syms)
dt = time.time() - t0
print(f"Fetched {len(quotes)} quotes from Angel One in {dt:.2f}s")

gainers = sorted(quotes.values(), key=lambda x: x['changePercent'], reverse=True)
print("Top 5 Gainers from Angel One across 200 stocks:")
for g in gainers[:5]:
    print(f"  {g['symbol']}: Rs {g['ltp']} (+{g['changePercent']}%, chg: {g['change']})")

print("Top 5 Losers from Angel One across 200 stocks:")
for l in gainers[-5:]:
    print(f"  {l['symbol']}: Rs {l['ltp']} ({l['changePercent']}%, chg: {l['change']})")
