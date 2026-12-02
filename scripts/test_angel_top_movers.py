import sys
sys.path.insert(0, '.')
from backend_py.engine.angel_engine import angel_engine
from backend_py.engine.market_engine import MarketEngine

me = MarketEngine.get_instance()
fno_syms = list(me.index_constituents_map.get('NIFTY FNO', []))
nifty50_syms = list(me.index_constituents_map.get('NIFTY 50', []))
nifty500_syms = list(me.index_constituents_map.get('NIFTY 500', []))

syms = list(dict.fromkeys(nifty50_syms + fno_syms + nifty500_syms[:100]))[:150]
print(f"Fetching {len(syms)} symbols from Angel One...")
quotes = angel_engine.get_quotes(syms)
print(f"Received {len(quotes)} quotes.")

gainers = sorted([q for q in quotes.values() if q['changePercent'] > 0], key=lambda x: x['changePercent'], reverse=True)
losers = sorted([q for q in quotes.values() if q['changePercent'] < 0], key=lambda x: x['changePercent'])

print("Top Gainers (Angel One):")
for g in gainers[:5]:
    print(f"  {g['symbol']}: Rs {g['ltp']} (+{g['changePercent']}%, chg: {g['change']})")

print("Top Losers (Angel One):")
for l in losers[:5]:
    print(f"  {l['symbol']}: Rs {l['ltp']} ({l['changePercent']}%, chg: {l['change']})")
