import glob

for f in glob.glob('data/volumelens_dump/assets/*.js'):
    txt = open(f, 'r', encoding='utf-8').read()
    if 'useChartSidePanel' in txt:
        print("Imported in", f)
