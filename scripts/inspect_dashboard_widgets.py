import glob
import re

for f in glob.glob('data/volumelens_dump/assets/*.js'):
    with open(f, 'r', encoding='utf-8') as fp:
        s = fp.read()
    if 'breakout-feed' in s:
        matches = set(re.findall(r'[\'\"`](/[^\'\"`]*breakout[^\'\"`]*)[\'\"`]', s))
        print(f, matches)
