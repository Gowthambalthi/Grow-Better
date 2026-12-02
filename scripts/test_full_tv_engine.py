import sys
sys.path.insert(0, '.')
import json, urllib.request, datetime
from backend_py.engine.orderflow_engine import orderflow_engine

clean = "RELIANCE"
# 1. Fetch 5m candles
c5m = orderflow_engine._fetch_yahoo_candles(clean, interval="5m")
# 2. Fetch 1m candles
c1m = orderflow_engine._fetch_yahoo_candles(clean, interval="1m")

print(f"5m candles: {len(c5m)}, 1m candles: {len(c1m)}")

# Map 1m candles by timestamp
m1_by_ts = sorted(c1m, key=lambda x: x["timestamp"])

# Enrich 5m candles with exact 1m aggregation
prev_m1_c = None
m1_deltas = []
for b in m1_by_ts:
    o, c, v = b["open"], b["close"], b["volume"]
    if c > o:
        d = v
        b_vol = v
        s_vol = 0
    elif c < o:
        d = -v
        b_vol = 0
        s_vol = v
    else:
        if prev_m1_c is not None and c > prev_m1_c:
            d = v
            b_vol = v
            s_vol = 0
        elif prev_m1_c is not None and c < prev_m1_c:
            d = -v
            b_vol = 0
            s_vol = v
        else:
            d = -v if prev_m1_c is not None and prev_m1_c < o else -v
            b_vol = 0
            s_vol = v
    m1_deltas.append({
        "ts": b["timestamp"],
        "delta": d,
        "buy": b_vol,
        "sell": s_vol,
        "vol": v,
        "close": c
    })
    prev_m1_c = c

print(f"Computed deltas for {len(m1_deltas)} 1m bars")

# Now align with 5m candles
enriched_5m = []
m1_idx = 0
running_cvd = 0

for i, c in enumerate(c5m):
    c_start = c["timestamp"]
    c_end = c5m[i+1]["timestamp"] if i+1 < len(c5m) else (c_start + 300000)
    
    sub_1m = [m for m in m1_deltas if c_start <= m["ts"] < c_end]
    if sub_1m:
        c_delta = sum(m["delta"] for m in sub_1m)
        c_buy = sum(m["buy"] for m in sub_1m)
        c_sell = sum(m["sell"] for m in sub_1m)
        c_vol = sum(m["vol"] for m in sub_1m) or c["volume"]
    else:
        # Fallback
        c_delta = c.get("delta", 0)
        c_vol = c.get("volume", 0)
        c_buy = (c_vol + c_delta) // 2
        c_sell = c_vol - c_buy

    running_cvd += c_delta
    enriched_5m.append({
        "date": c["date"],
        "open": c["open"],
        "close": c["close"],
        "volume": c_vol,
        "delta": c_delta,
        "cvd": running_cvd
    })

for c in enriched_5m[-8:]:
    print(f"{c['date'][:16]} | Vol: {c['volume']} | Delta: {c['delta']} ({c['delta']/1000:.2f} K) | CVD: {c['cvd']/1000:.2f} K")
