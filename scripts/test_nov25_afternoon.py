import sys
sys.path.insert(0, '.')
import json, urllib.request, datetime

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
        "dt": dt,
        "ts": int(ts * 1000),
        "open": float(o), "high": float(h), "low": float(l), "close": float(c),
        "volume": int(v)
    })

nov25_bars = [b for b in m1_bars if b["dt"].strftime("%Y-%m-%d") == "2026-11-25"]
print("Nov 25 afternoon 5m bars:")

# Group all Nov 25 into 5m
buckets = {}
prev_c = None
for b in nov25_bars:
    dt = b["dt"]
    b_min = (dt.minute // 5) * 5
    b_dt = dt.replace(minute=b_min, second=0, microsecond=0)
    k = b_dt.strftime("%H:%M")
    if k not in buckets:
        buckets[k] = {"vol": 0, "delta": 0, "m1": []}
    
    o, c, v = b["open"], b["close"], b["volume"]
    if c > o:
        d = v
    elif c < o:
        d = -v
    else:
        d = v if (prev_c is not None and c > prev_c) else (-v if (prev_c is not None and c < prev_c) else v)
    buckets[k]["vol"] += v
    buckets[k]["delta"] += d
    buckets[k]["m1"].append((dt.strftime("%H:%M"), o, c, v, d))
    prev_c = c

for k in sorted(buckets.keys())[-8:]:
    b = buckets[k]
    print(f"5m {k} | Vol: {b['vol']} | Delta: {b['delta']} ({b['delta']/1000:.2f} K)")
