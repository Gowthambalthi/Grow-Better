import os, re

assets_dir = "data/volumelens_dump/assets"
all_endpoints = set()

# Pattern for axios or fetch calls: .get("..."), .post("..."), etc.
# Also "/api/..." strings
p1 = re.compile(r'\.(?:get|post|put|delete|patch)\s*\(\s*[`"\']([^`"\'\?\$]+)')
p2 = re.compile(r'["\'](/api/[^"\'\?\$]+)["\']')

for fname in os.listdir(assets_dir):
    if not fname.endswith(".js"):
        continue
    fpath = os.path.join(assets_dir, fname)
    with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
        c = f.read()
        for m in p1.findall(c):
            if m.startswith("/"):
                all_endpoints.add(m)
        for m in p2.findall(c):
            all_endpoints.add(m)

print(f"Total discovered frontend endpoint paths: {len(all_endpoints)}")
for ep in sorted(all_endpoints):
    print("  ENDPOINT:", ep)
