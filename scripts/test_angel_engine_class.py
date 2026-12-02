import sys
import os
sys.path.insert(0, os.getcwd())

from backend_py.engine.angel_engine import angel_engine

print("Initialized AngelEngine singleton.")
print(f"Token universe count: {len(angel_engine.symbol_to_token)}")
print(f"Is connected: {angel_engine.is_connected()}")
status = angel_engine.get_status()
print("Broker status:", status)

# Test Profile
prof = angel_engine.get_profile()
print("Profile success:", prof.get("success"), "Name:", prof.get("profile", {}).get("name"))

# Test Quotes for a batch of stocks
quotes = angel_engine.get_quotes(["CHENNPETRO", "RELIANCE", "TCS", "HDFCBANK", "JAYKAY"])
print(f"Fetched quotes for {len(quotes)} stocks:")
for sym, q in quotes.items():
    print(f"  {sym}: LTP={q['ltp']}, Chg={q['change']}, Pct={q['changePercent']}%, Vol={q['volume']}")

# Test Historical Candles
candles = angel_engine.get_historical_candles("TCS", "2024-11-01", "2024-11-20", interval="ONE_DAY")
print(f"Fetched {len(candles)} candles for TCS:")
if candles:
    print("  First candle:", candles[0])
    print("  Last candle:", candles[-1])
