import os, re, json

dump_dir = "data/volumelens_dump"

# Find all route paths in the JS bundles
routes = set()
api_calls = set()

route_pattern = re.compile(r'path:\s*["\']([^"\']+)["\']')
fetch_pattern = re.compile(r'(?:fetch|axios(?:\.get|\.post)?)\s*\(\s*[`"\']([^`"\']+)[`"\']')
api_pattern = re.compile(r'["\'](/api/[^"\']+)["\']|["\'](/v1/[^"\']+)["\']')

for root, dirs, files in os.walk(dump_dir):
    for f in files:
        if f.endswith(('.js', '.html')):
            fpath = os.path.join(root, f)
            try:
                with open(fpath, "r", encoding="utf-8", errors="ignore") as file:
                    content = file.read()
                    for m in route_pattern.findall(content):
                        routes.add(m)
                    for m in fetch_pattern.findall(content):
                        api_calls.add(m)
                    for m in api_pattern.findall(content):
                        for g in m:
                            if g:
                                api_calls.add(g)
            except Exception as e:
                pass

print(f"Discovered {len(routes)} frontend routes:")
for r in sorted(routes):
    print("  ROUTE:", r)

print(f"\nDiscovered {len(api_calls)} API calls / paths:")
for a in sorted(api_calls):
    if any(k in a for k in ["chart", "orderflow", "pulse", "screen", "fno", "market", "sector", "backtest"]):
        print("  API:", a)
