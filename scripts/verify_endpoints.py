import urllib.request
import json

def test_ep(path):
    url = f"http://localhost:4000{path}"
    req = urllib.request.Request(url)
    with urllib.request.urlopen(req, timeout=5) as res:
        data = json.loads(res.read().decode())
        print(f"=== {path} ===")
        print("Keys:", list(data.keys()))
        if "stocks" in data and data["stocks"]:
            print("First stock:", data["stocks"][0])
        elif "items" in data.get("data", {}) and data["data"]["items"]:
            print("First item:", data["data"]["items"][0])
        elif "indices" in data:
            print("Indices count:", len(data["indices"]))
            print("First index:", data["indices"][0])

test_ep("/market/52-week-high?threshold=5")
test_ep("/market/all-time-high?threshold=2")
test_ep("/global-markets")
test_ep("/market/indices")
test_ep("/market/index-constituents?index=NIFTY%20AUTO")
