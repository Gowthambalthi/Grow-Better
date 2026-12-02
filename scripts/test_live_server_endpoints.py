import requests

base = "http://localhost:4000"

# 1. Test Broker Status
r_broker = requests.get(f"{base}/api/broker/settings/status")
print("Broker status code:", r_broker.status_code)
print("Broker data:", r_broker.json())

# 2. Test Angel One Quotes
r_quotes = requests.get(f"{base}/api/broker/angelone/quotes?symbols=CHENNPETRO,JAYKAY,RELIANCE,TCS")
print("\nAngel One Quotes code:", r_quotes.status_code)
print("Angel One Quotes count:", r_quotes.json().get("count"))
for sym, q in r_quotes.json().get("quotes", {}).items():
    print(f"  {sym}: LTP={q['ltp']} Chg={q['change']} ({q['changePercent']}%)")

# 3. Test Angel One Backtest Summary
r_summary = requests.get(f"{base}/api/backtests/angelone/summary")
print("\nAngel One Backtest Summary code:", r_summary.status_code)
print("Engines:", list(r_summary.json().get("summary", {}).keys()))

# 4. Test Top Movers
r_movers = requests.get(f"{base}/api/market/top-movers?capFilter=all")
print("\nTop Movers code:", r_movers.status_code)
gainers = r_movers.json().get("gainers", [])
print(f"Top 6 Gainers count: {len(gainers)}")
for i, g in enumerate(gainers[:6], 1):
    print(f"  #{i} {g['symbol']} ₹{g['price']} +{g['changePercent']}% (+₹{g['change']}) {g['sector']}")
