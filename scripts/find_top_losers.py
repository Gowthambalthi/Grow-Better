import os
import re

target_dir = 'data/volumelens_dump/assets'
for f in os.listdir(target_dir):
    if f.endswith('.js'):
        path = os.path.join(target_dir, f)
        with open(path, 'r', encoding='utf-8', errors='ignore') as fp:
            txt = fp.read()
            if 'Top Losers' in txt or 'top-losers' in txt or 'APLAPOLLO' in txt:
                print(f"Found in {f}")
                for m in re.finditer(r'Top Losers', txt, re.IGNORECASE):
                    print(txt[max(0, m.start()-100):min(len(txt), m.start()+200)])
