import sys
sys.path.insert(0, '.')
import datetime
from backend_py.engine.angel_engine import angel_engine
from backend_py.engine.orderflow_engine import orderflow_engine

clean = "RELIANCE"
today_s = datetime.date.today().strftime("%Y-%m-%d")
from_s = (datetime.date.today() - datetime.timedelta(days=5)).strftime("%Y-%m-%d")

# 1. Angel One
ac = angel_engine.get_historical_candles(clean, from_s, today_s, "FIVE_MINUTE")
print(f"Angel One candles: {len(ac) if ac else 0}")
if ac:
    print("Angel last 3 candles:")
    for c in ac[-3:]:
        print("  ", c)

# 2. Yahoo
yc = orderflow_engine._fetch_yahoo_candles(clean, interval="5m")
print(f"Yahoo candles: {len(yc) if yc else 0}")
if yc:
    print("Yahoo last 3 candles:")
    for c in yc[-3:]:
        print("  ", c)
