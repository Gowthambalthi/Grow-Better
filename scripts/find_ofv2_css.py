import glob, re

for f in glob.glob('data/volumelens_dump/assets/*.css'):
    txt = open(f, 'r', encoding='utf-8').read()
    if '.ofv2' in txt:
        print("Found .ofv2 in", f)
        for m in re.finditer(r'\.ofv2[a-zA-Z0-9_-]*', txt):
            print("  ", m.group(0))
            if m.start() > 500:
                break
