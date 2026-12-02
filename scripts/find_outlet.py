txt = open('data/volumelens_dump/assets/Layout-Dg9fB4Sy.js', 'r', encoding='utf-8').read()
import re
for m in re.finditer(r'Outlet|<main|main\b', txt):
    idx = m.start()
    print("Outlet/main at", idx, ":", txt[max(0, idx-50):idx+150])
