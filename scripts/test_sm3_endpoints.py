import urllib.request, json

endpoints = [
    "/smart-money/fii-dii/oi?days=30",
    "/smart-money/fii-dii/pressure?days=10",
    "/smart-money/fii-dii/trends?days=30",
    "/smart-money/bulk-deals/clients/top?days=30",
    "/smart-money/bulk-deals/scan/repeated-buying?days=30&minOccurrences=3",
    "/smart-money/bulk-deals/symbol/RELIANCE/buyers",
    "/smart-money/bulk-deals/clients/VANGUARD/stocks?days=30",
    "/smart-money/volatility/scan?limit=50",
    "/investors",
    "/investors/ASHISH%20KACHOLIA/portfolio?days=30",
    "/investors/ASHISH%20KACHOLIA/activity?days=30",
    "/technical-scanner/52w-high-breakouts",
    "/technical-scanner/consolidation-breakouts",
    "/technical-scanner/smart-money-breakouts"
]

print("Testing all 14 SmartMoney-v3 endpoints:")
for ep in endpoints:
    url = f"http://127.0.0.1:4000/api{ep}"
    try:
        req = urllib.request.urlopen(url, timeout=3)
        data = json.loads(req.read().decode())
        print(f"  [OK 200] {ep} -> keys: {list(data.keys())[:4]}")
    except urllib.error.HTTPError as e:
        print(f"  [FAIL {e.code}] {ep}")
    except Exception as e:
        print(f"  [ERROR] {ep}: {e}")
