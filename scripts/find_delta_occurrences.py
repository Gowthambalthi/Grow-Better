import glob, re

print("Searching for delta in public/chart-viewer.html and public/js/...")
for p in ["public/chart-viewer.html"] + glob.glob("public/js/**/*.js", recursive=True):
    try:
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            c = f.read()
            matches = [m.start() for m in re.finditer(r'delta', c, re.IGNORECASE)]
            if matches:
                print(f"{p}: {len(matches)} occurrences")
    except Exception as e:
        pass
