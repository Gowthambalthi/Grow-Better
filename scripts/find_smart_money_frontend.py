import re
import glob

print("Scanning public/*.js and public/*.html...")
for p in glob.glob("public/*.js") + glob.glob("public/*.html"):
    try:
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            c = f.read()
            matches = re.findall(r'/api/smart-money[a-zA-Z0-9_\-/]*', c)
            if matches:
                print(f"File {p} calls endpoints: {set(matches)}")
            if "smartMoneySummary" in c:
                print(f"File {p} references smartMoneySummary")
    except Exception as e:
        pass
