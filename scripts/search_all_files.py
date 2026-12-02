import glob, os

for root, dirs, files in os.walk('data/volumelens_dump'):
    for f in files:
        path = os.path.join(root, f)
        try:
            txt = open(path, 'r', encoding='utf-8', errors='ignore').read()
            if 'ofv2-chartrow' in txt:
                print("Found ofv2-chartrow in", path)
        except Exception:
            pass
