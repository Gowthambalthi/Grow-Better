import glob, os

for p in glob.glob("backend_py/**/*.py", recursive=True) + glob.glob("routes/**/*.js", recursive=True) + ["Server.js"]:
    try:
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            c = f.read()
            if "volumelens/stock" in c:
                print(f"Found in: {p}")
    except:
        pass
