import glob, re

for p in glob.glob("public/**/*.html", recursive=True) + glob.glob("public/**/*.js", recursive=True):
    if "vendor" in p: continue
    try:
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            c = f.read()
            m = re.findall(r'[a-zA-Z0-9_\.]*delta[a-zA-Z0-9_\.]*', c, re.IGNORECASE)
            # filter out DELTACORP
            m = [x for x in m if 'deltacorp' not in x.lower()]
            if m:
                print(f"{p}: {set(m)}")
    except:
        pass
