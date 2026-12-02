import requests
import json

BASE = "http://127.0.0.1:4000"

indices = [
    "NIFTY 50", "FNO", "NIFTY MIDCAP 100", "NIFTY MIDCAP 150", "NIFTY SMLCAP 250", "NIFTY 500",
    "NIFTY BANK", "NIFTY FINANCIAL SERVICES", "NIFTY PVT BANK", "NIFTY PSU BANK", "NIFTY IT", 
    "NIFTY PHARMA", "NIFTY AUTO", "NIFTY FMCG", "NIFTY METAL", "NIFTY ENERGY", "NIFTY OIL & GAS", 
    "NIFTY REALTY", "NIFTY MEDIA", "NIFTY CONSUMER DURABLES", "NIFTY INFRASTRUCTURE", 
    "NIFTY CONSUMPTION", "NIFTY COMMODITIES", "NIFTY INDIA DEFENCE",
    "all", "large", "mid", "small"
]

periods = ["d", "w", "m", "3m", "6m", "1y"]

print("--- Testing /api/market/index-constituents ---")
empty_constituents = []
for idx in indices:
    url = f"{BASE}/api/market/index-constituents?index={idx}&period=d"
    try:
        r = requests.get(url, timeout=3)
        data = r.json()
        stocks = data.get("stocks", [])
        if len(stocks) == 0:
            empty_constituents.append((idx, len(stocks)))
        else:
            print(f"  OK {idx:25s}: {len(stocks)} stocks (top: {stocks[0]['symbol']} {stocks[0]['pChange']}%)")
    except Exception as e:
        empty_constituents.append((idx, str(e)))

print(f"\nEmpty constituents for: {empty_constituents}")

print("\n--- Testing /api/market/top-movers filters ---")
top_mover_filters = ["all", "large", "mid", "small", "fno", "NIFTY 50", "NIFTY BANK", "NIFTY IT", "NIFTY AUTO"]
empty_movers = []
for f in top_mover_filters:
    for param in ["capFilter", "marketFilter", "index"]:
        url = f"{BASE}/api/market/top-movers?{param}={f}"
        try:
            r = requests.get(url, timeout=3)
            data = r.json()
            gainers = data.get("gainers", [])
            losers = data.get("losers", [])
            if len(gainers) == 0 and len(losers) == 0:
                empty_movers.append((param, f, 0, 0))
            else:
                print(f"  OK {param}={f:15s}: {len(gainers)} gainers, {len(losers)} losers")
        except Exception as e:
            empty_movers.append((param, f, str(e)))

print(f"\nEmpty top movers: {empty_movers}")

print("\n--- Testing /api/market/momentum-leaders ---")
for cap in ["large", "mid", "small", "all"]:
    for tf in ["daily", "weekly", "monthly"]:
        url = f"{BASE}/api/market/momentum-leaders?limit=12&capFilter={cap}&timeframe={tf}"
        try:
            r = requests.get(url, timeout=3)
            data = r.json()
            leaders = data.get("leaders", [])
            print(f"  OK cap={cap:6s} tf={tf:8s}: {len(leaders)} leaders")
        except Exception as e:
            print(f"  ERR cap={cap} tf={tf}: {e}")

print("\n--- Testing /api/sector-map/overview and /api/sector-map/today ---")
try:
    r = requests.get(f"{BASE}/api/sector-map/overview", timeout=3)
    data = r.json()
    ov_sec = data.get("overview", {}).get("sectors", [])
    print("  Sector Map Overview:", data.get("success"), "sectors:", len(ov_sec))
    r = requests.get(f"{BASE}/api/sector-map/today", timeout=3)
    data = r.json()
    td_sec = data.get("today", {}).get("sectors", [])
    print("  Sector Map Today:", data.get("success"), "asOf:", data.get("today", {}).get("asOf"), "sectors:", len(td_sec))
except Exception as e:
    print("  Sector Map ERR:", e)

print("\n--- Testing /api/backtests/market-pulse ---")
try:
    r = requests.get(f"{BASE}/api/backtests/market-pulse", timeout=3)
    data = r.json()
    print("  Market Pulse Backtests:", data.get("success"), "components:", len(data.get("components", [])))
except Exception as e:
    print("  Backtest ERR:", e)

print("\n--- Testing Smart Money / FII-DII ---")
for ep in ["trends?days=30", "pressure?days=10", "oi?days=30"]:
    try:
        r = requests.get(f"{BASE}/api/smart-money/fii-dii/{ep}", timeout=3)
        data = r.json()
        print(f"  FII-DII {ep:18s}: success={data.get('success')}, data keys={list(data.keys())}")
    except Exception as e:
        print(f"  FII-DII {ep} ERR:", e)
