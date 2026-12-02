import glob, re

for f in glob.glob('data/volumelens_dump/assets/*.css'):
    txt = open(f, 'r', encoding='utf-8').read()
    if 'ofv2-main' in txt:
        print("Found ofv2-main in", f)
        for m in re.finditer(r'\.ofv2-main[^{]*\{[^}]*\}', txt):
            print("  ", m.group(0))
