import sys
sys.path.insert(0, '.')
from backend_py.engine.market_engine import MarketEngine

me = MarketEngine.get_instance()
syms = ["ACE", "AEROFLEX", "TATASTEEL", "M&M", "RELIANCE"]
for s in syms:
    m = me.stock_metrics.get(s)
    if m:
        print(f"Stock {s}: Price={m['currentPrice']}, Prev={m['prevClose']}, %={m['todayChangePercent']}")
    else:
        print(f"Stock {s} NOT FOUND in metrics!")
