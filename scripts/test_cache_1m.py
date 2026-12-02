import sys
sys.path.insert(0, '.')
import json, urllib.request, datetime
from backend_py.engine.orderflow_engine import orderflow_engine

# Update iv_map in orderflow_engine for test
orderflow_engine._yahoo_cache = {}

url = "https://query1.finance.yahoo.com/v8/finance/chart/RELIANCE.NS?interval=1m&range=5d"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
with urllib.request.urlopen(req) as resp:
    data = json.loads(resp.read().decode())
res = data["chart"]["result"][0]
ts_list = res.get("timestamp") or []
q = res.get("indicators", {}).get("quote", [{}])[0]
opens, highs, lows, closes, vols = q.get("open", []), q.get("high", []), q.get("low", []), q.get("close", []), q.get("volume", [])
ist_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
m1_bars = []
for i, ts in enumerate(ts_list):
    o, h, l, c, v = opens[i], highs[i], lows[i], closes[i], vols[i]
    if None in (o, h, l, c, v):
        continue
    dt = datetime.datetime.fromtimestamp(ts, tz=ist_tz)
    m1_bars.append({
        "date": dt.strftime("%Y-%m-%dT%H:%M:00+05:30"),
        "timestamp": int(ts * 1000),
        "open": float(o), "high": float(h), "low": float(l), "close": float(c),
        "volume": int(v)
    })

print(f"Total 1m bars: {len(m1_bars)}")

# Cache it so orderflow_engine uses it
orderflow_engine._yahoo_cache["RELIANCE_1m"] = (time.time() if 'time' in globals() else 9999999999, m1_bars)
print("Cached 1m bars successfully.")
