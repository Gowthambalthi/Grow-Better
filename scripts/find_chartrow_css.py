import glob, re

for f in glob.glob('data/volumelens_dump/assets/*.css'):
    txt = open(f, 'r', encoding='utf-8').read()
    if 'ofv2-chartrow' in txt or 'ofv2-chartarea' in txt:
        print("Found in", f)
        for m in re.finditer(r'\.ofv2-chart[a-zA-Z0-9_-]*[^{]*\{[^}]*\}', txt):
            print("  ", m.group(0))
