import sys, os
sys.path.insert(0, os.path.abspath("."))
from backend_py.engine.angel_engine import angel_engine
from backend_py.engine.market_engine import MarketEngine
import time

me = MarketEngine.get_instance()
me.initialize()

fno_syms = list(me.index_constituents_map.get('FNO', []))
print(f"FNO symbols count: {len(fno_syms)}")

t0 = time.time()
quotes = angel_engine.get_quotes(fno_syms)
dt = time.time() - t0
print(f"Fetched {len(quotes)} Angel One F&O quotes in {dt:.2f}s")

gainers = sorted([q for q in quotes.values() if q['changePercent'] > 0], key=lambda x: x['changePercent'], reverse=True)
losers = sorted([q for q in quotes.values() if q['changePercent'] < 0], key=lambda x: x['changePercent'])

print(f"\nTOP 5 ANGEL ONE FNO GAINERS: Total {len(gainers)}")
for g in gainers[:5]:
    print(f"  {g['symbol']:12s} LTP: {g['ltp']:8.2f}  Chg: {g['change']:+6.2f} ({g['changePercent']:+.2f}%)  Vol: {g['volume']:,}")

print(f"\nTOP 5 ANGEL ONE FNO LOSERS: Total {len(losers)}")
for l in losers[:5]:
    print(f"  {l['symbol']:12s} LTP: {l['ltp']:8.2f}  Chg: {l['change']:+6.2f} ({l['changePercent']:+.2f}%)  Vol: {l['volume']:,}")
