import os, re, sys
sys.path.insert(0, ".")

with open("backend_py/server.py", "r", encoding="utf-8") as f:
    server_code = f.read()

registered = set(re.findall(r'register_dual_endpoint\(["\']([^"\']+)["\']', server_code))
direct_routes = set(re.findall(r'@(?:app|socket_app)\.(?:get|post|put|delete|patch|api_route)\(["\']([^"\']+)["\']', server_code))
all_registered = registered.union(direct_routes)

def norm(p):
    return re.sub(r'\{[^}]+\}', '', p).rstrip('/')

norm_registered = {norm(p) for p in all_registered}

# Run discovery
assets_dir = "data/volumelens_dump/assets"
discovered = set()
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
                discovered.add(m)
        for m in p2.findall(c):
            discovered.add(m)

missing = []
for ep in sorted(discovered):
    nep = norm(ep)
    matched = any(nep == r or nep.startswith(r) or (r and r in nep) for r in norm_registered if len(r) > 2)
    if not matched:
        missing.append(ep)

print(f"Total discovered: {len(discovered)}")
print(f"Total missing: {len(missing)}")

print("\nCritical missing non-admin endpoints:")
for m in missing:
    if not m.startswith('/admin') and not m.startswith('/track'):
        print("  -", m)
