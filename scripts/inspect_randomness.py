import os
import re

print("Searching for Math.random or jitter in backend_py and data/volumelens_dump...")

def scan_dir(dirpath):
    for root, dirs, files in os.walk(dirpath):
        for f in files:
            if f.endswith(('.js', '.py', '.html')):
                full_path = os.path.join(root, f)
                try:
                    with open(full_path, 'r', encoding='utf-8', errors='ignore') as fp:
                        content = fp.read()
                        if 'Math.random' in content or 'random.uniform' in content or 'random.choice' in content:
                            matches_mr = len(re.findall(r'Math\.random', content))
                            matches_ru = len(re.findall(r'random\.(uniform|choice|random|gauss)', content))
                            if matches_mr > 0 or matches_ru > 0:
                                print(f"{full_path}: Math.random={matches_mr}, random.*={matches_ru}")
                except Exception as e:
                    pass

scan_dir('data/volumelens_dump/assets')
scan_dir('backend_py')
