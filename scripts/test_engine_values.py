import sys
sys.path.insert(0, '.')
import pandas as pd
from backend_py.engine.market_engine import MarketEngine

me = MarketEngine.get_instance()
print("Stock metrics count:", len(me.stock_metrics))
for sym in ["ACE", "RELIANCE", "TATASTEEL", "M&M"]:
    m = me.stock_metrics.get(sym, {})
    print(f"Stock {sym}:")
    print(f"  Price: {m.get('currentPrice')}, Prev: {m.get('prevClose')}, %: {m.get('todayChangePercent')}")
    print(f"  SMA50: {m.get('sma50')}, High21D: {m.get('high21D')}, Vol20D: {m.get('volumeAvg20D')}")
