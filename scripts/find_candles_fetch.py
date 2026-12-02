import glob
import re

for f in glob.glob('data/volumelens_dump/assets/*.js'):
    txt = open(f, 'r', encoding='utf-8').read()
    if 'candle' in txt.lower():
        # find fetch or axios or socket
        for m in re.finditer(r'(\.get\([^)]+\)|socket\.emit\([^)]+\)|fetch\([^)]+\))', txt):
            snippet = m.group(0)
            if any(k in snippet.lower() for k in ['candle', 'ohlc', 'history', 'bar']):
                print(f, snippet[:120])
