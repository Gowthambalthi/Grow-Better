import glob, os

print("Searching for strategy showdown UI...")
for p in glob.glob("public/**/*.html", recursive=True) + glob.glob("public/**/*.js", recursive=True):
    try:
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            c = f.read()
            if "strategy-showdown" in c or "strategyShowdown" in c or "winnerLabel" in c:
                print(f"Found in: {p}")
    except:
        pass
