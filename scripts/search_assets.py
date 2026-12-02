import os, glob

asset_dir = 'data/volumelens_dump/assets'
files = glob.glob(os.path.join(asset_dir, '*.*'))

terms = [
    'AI Market Eye',
    'FREE preview',
    'Share this read',
    'Maybe later',
    'Volume Breakout',
    'Breakout Detected',
    'Add Filter',
    'Share board?',
    'Top Losers',
]

results = {t: [] for t in terms}

for f in files:
    try:
        with open(f, 'r', encoding='utf-8', errors='ignore') as fp:
            content = fp.read()
            for t in terms:
                if t in content:
                    results[t].append(os.path.basename(f))
    except Exception as e:
        pass

for t, matched in results.items():
    print(f"{t}: {matched}")
