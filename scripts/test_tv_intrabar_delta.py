import sys
sys.path.insert(0, '.')
import json, urllib.request, urllib.parse, datetime

# Test fetching 1m candles for RELIANCE from Yahoo Finance
url = "https://query1.finance.yahoo.com/v8/finance/chart/RELIANCE.NS?interval=1m&range=5d"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
try:
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read().decode())
    res = data["chart"]["result"][0]
    ts_list = res.get("timestamp") or []
    q = res.get("indicators", {}).get("quote", [{}])[0]
    opens, highs, lows, closes, vols = q.get("open", []), q.get("high", []), q.get("low", []), q.get("close", []), q.get("volume", [])
    print(f"Total 1m bars fetched: {len(ts_list)}")
    
    # Group 1m bars into 5m buckets
    buckets = {}
    ist_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
    for i, ts in enumerate(ts_list):
        o, h, l, c, v = opens[i], highs[i], lows[i], closes[i], vols[i]
        if None in (o, h, l, c, v):
            continue
        dt = datetime.datetime.fromtimestamp(ts, tz=ist_tz)
        # Bucket to 5m floor
        b_min = (dt.minute // 5) * 5
        b_dt = dt.replace(minute=b_min, second=0, microsecond=0)
        b_key = b_dt.isoformat()
        
        # 1m delta: close > open ? +v : (close < open ? -v : 0)
        d_1m = v if c > o else (-v if c < o else 0)
        
        if b_key not in buckets:
            buckets[b_key] = {
                "time": b_key,
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "volume": 0,
                "delta": 0,
                "m1_bars": []
            }
        b = buckets[b_key]
        b["high"] = max(b["high"], h)
        b["low"] = min(b["low"], l)
        b["close"] = c
        b["volume"] += v
        b["delta"] += d_1m
        b["m1_bars"].append((dt.strftime("%H:%M"), o, c, v, d_1m))

    print(f"Total 5m buckets formed: {len(buckets)}")
    
    # Print sample 5m candles with their delta in K
    for b_key in list(buckets.keys())[-10:]:
        b = buckets[b_key]
        print(f"{b['time'][:16]} | O: {b['open']} | H: {b['high']} | L: {b['low']} | C: {b['close']} | Vol: {b['volume']} | Delta: {b['delta']} ({b['delta']/1000:.2f} K)")
        for m in b['m1_bars']:
            print(f"   1m {m[0]} O={m[1]} C={m[2]} V={m[3]} -> d={m[4]}")
except Exception as e:
    print("Error:", e)
