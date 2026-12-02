import glob, re
for p in glob.glob('data/volumelens_dump/assets/index-*.js'):
    with open(p, 'r', encoding='utf-8') as f:
        c = f.read()
    routes = re.findall(r'path:\s*"([^"]+)"', c)
    print(p, routes)
