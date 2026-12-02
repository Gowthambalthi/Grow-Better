import urllib.request, json

req = urllib.request.urlopen("http://localhost:4000/api/backtests/all")
d = json.loads(req.read().decode("utf-8"))
print("Engines covered in Master Aggregator:")
for k, v in d["engines"].items():
    print(f"  - {k}:")
    if isinstance(v, dict):
        if "portfolio" in v:
            print(f"      Portfolio WR: {v['portfolio']['win_rate_pct']}%, E(R): {v['portfolio']['expectancy_r']}")
        if "strategies" in v:
            print(f"      Strategies: {list(v['strategies'].keys())}")
        if "genuine_catalysts" in v:
            print(f"      Genuine WR: {v['genuine_catalysts']['win_rate']}%, E(R): {v['genuine_catalysts']['expectancy_r']}")
    elif isinstance(v, list):
        print(f"      Market Pulse Components: {len(v)} components")
