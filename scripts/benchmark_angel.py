import time
from backend_py.engine.angel_engine import angel_engine
from backend_py.engine.market_engine import MarketEngine

me = MarketEngine.get_instance()
nifty50_syms = list(me.index_constituents_map.get('NIFTY 50', []))
print('Nifty 50 syms count:', len(nifty50_syms))

t0 = time.time()
quotes = angel_engine.get_quotes(nifty50_syms)
dt = time.time() - t0
print(f"Fetched {len(quotes)} quotes from Angel One in {dt:.2f}s")

gainers = sorted(quotes.values(), key=lambda x: x['changePercent'], reverse=True)
print("Top 5 Gainers in Nifty 50 from Angel One:")
for g in gainers[:5]:
    print(f"  {g['symbol']}: Rs {g['ltp']} ({g['changePercent']}%, chg: {g['change']})")

print("Top 5 Losers in Nifty 50 from Angel One:")
for l in gainers[-5:]:
    print(f"  {l['symbol']}: Rs {l['ltp']} ({l['changePercent']}%, chg: {l['change']})")
