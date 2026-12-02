import urllib.request, json, urllib.parse

for idx in ["all", "NIFTY 50", "NIFTY BANK", "NIFTY IT", "NIFTY AUTO", "FNO"]:
    url = f"http://localhost:4000/api/market/top-movers?index={urllib.parse.quote(idx)}"
    req = urllib.request.urlopen(url)
    d = json.loads(req.read().decode("utf-8"))
    g = [x["symbol"] for x in d.get("gainers", [])]
    l = [x["symbol"] for x in d.get("losers", [])]
    print(f"Filter: {idx} -> Gainers: {len(g)}, Losers: {len(l)}")
    if g:
        print("   Top G:", g[:3])
    if l:
        print("   Top L:", l[:3])
