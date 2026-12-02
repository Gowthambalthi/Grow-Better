import glob

for p in glob.glob("public/**/*.html", recursive=True) + glob.glob(".freebuff/**/*.html", recursive=True):
    try:
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            c = f.read()
            if 'showdownTbody' in c and '<tbody' in c:
                print("Found showdown HTML in:", p)
    except:
        pass
