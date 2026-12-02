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
c_1305 = [b for b in nov25_bars if b["dt"].strftime("%H:%M") in ["13:05", "13:06", "13:07", "13:08", "13:09"]]

prev_c = None
d_tot = 0
for b in c_1305:
    o, c, v = b["open"], b["close"], b["volume"]
    if c > o:
        d = v
    elif c < o:
        d = -v
    else:
        # Uptick / downtick rule against previous close
        if prev_c is not None and c > prev_c:
            d = v
        elif prev_c is not None and c < prev_c:
            d = -v
        else:
            d = -v if prev_c is not None and prev_c < o else (-v)
    d_tot += d
    prev_c = c
    print(f"  {b['dt'].strftime('%H:%M')} O={o:.2f} C={c:.2f} V={v} -> d={d}")

print(f"\nComputed 5m Delta at 13:05: {d_tot} ({d_tot/1000:.2f} K)")
print(f"TradingView Screenshot 13:05: -143.38 K")
