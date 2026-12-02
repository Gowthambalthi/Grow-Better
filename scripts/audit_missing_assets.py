import os, re

assets_dir = "data/volumelens_dump/assets"
all_files = set(os.listdir(assets_dir))

missing_imports = {}

for fname in all_files:
    if not fname.endswith(".js"):
        continue
    fpath = os.path.join(assets_dir, fname)
    try:
        with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
            c = f.read()
            # find imports from "./..."
            imps = re.findall(r'from\s*["\']\./([^"\']+)["\']|import\s*["\']\./([^"\']+)["\']', c)
            for m in imps:
                dep = m[0] or m[1]
                if dep and dep not in all_files:
                    if fname not in missing_imports:
                        missing_imports[fname] = []
                    missing_imports[fname].append(dep)
    except Exception as e:
        pass

print(f"Files with missing dependencies: {len(missing_imports)}")
for k, v in list(missing_imports.items())[:20]:
    print(f"{k} is missing:")
    for dep in v:
        print("   -", dep)
