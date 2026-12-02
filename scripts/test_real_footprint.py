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
        "open": round(float(o), 2),
        "high": round(float(h), 2),
        "low": round(float(l), 2),
        "close": round(float(c), 2),
        "volume": int(v)
    })

# Check 5m candle at 10:45 on Nov 27
c_1045 = [b for b in m1_bars if b["dt"].strftime("%Y-%m-%d %H:%M") >= "2026-11-27 10:45" and b["dt"].strftime("%Y-%m-%d %H:%M") < "2026-11-27 10:50"]
print(f"10:45 1m sub-bars count: {len(c_1045)}")

# Accumulate footprint price levels directly from 1m sub-bars
price_map = {}
prev_c = None
total_buy_vol = 0
total_sell_vol = 0

for b in c_1045:
    o, h, l, c, v = b["open"], b["high"], b["low"], b["close"], b["volume"]
    # Lee-ready trade classification on 1m
    if c > o:
        is_buy = True
    elif c < o:
        is_buy = False
    else:
        is_buy = (c >= prev_c) if prev_c is not None else True
    prev_c = c

    # 1m bar volume belongs to buyer or seller
    if is_buy:
        total_buy_vol += v
    else:
        total_sell_vol += v

    # Distribute volume across the price levels the 1m bar traversed (e.g. 0.5 step)
    levels = []
    p_step = 0.5
    curr_p = round(round(l / p_step) * p_step, 2)
    max_p = round(round(h / p_step) * p_step, 2)
    while curr_p <= max_p + 0.01:
        levels.append(curr_p)
        curr_p = round(curr_p + p_step, 2)
    if not levels:
        levels = [round(c, 2)]

    # Weight more volume near the close of the 1m bar
    lvl_v = v // len(levels)
    rem = v % len(levels)

    for idx, p in enumerate(levels):
        if p not in price_map:
            price_map[p] = {"bidVolume": 0, "askVolume": 0, "totalVolume": 0}
        vol_at_p = lvl_v + (rem if idx == len(levels)-1 else 0)
        if is_buy:
            price_map[p]["askVolume"] += vol_at_p
        else:
            price_map[p]["bidVolume"] += vol_at_p
        price_map[p]["totalVolume"] += vol_at_p

print(f"\nTotal Candle Volume: {sum(b['volume'] for b in c_1045)}")
print(f"Total Buy Volume: {total_buy_vol}")
print(f"Total Sell Volume: {total_sell_vol}")
print(f"Actual Delta: {total_buy_vol - total_sell_vol} ({(total_buy_vol - total_sell_vol)/1000:.2f} K)")

print("\nActual Footprint Price Rows (from 1m trades):")
for p in sorted(price_map.keys(), reverse=True):
    row = price_map[p]
    print(f"  ₹{p:.2f} | Bid: {row['bidVolume']} | Ask: {row['askVolume']} | Tot: {row['totalVolume']} | Row Δ: {row['askVolume'] - row['bidVolume']}")
