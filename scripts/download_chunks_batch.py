import urllib.request
import os

with open('scripts/analyze_index_js.py', 'r') as f:
    pass

# Read the chunks from previous output
import re
with open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8') as f:
    text = f.read()

chunks = sorted(list(set(re.findall(r'[\w\-]+\.js', text))))
print(f"Downloading {len(chunks)} chunks from VolumeLens...")

os.makedirs('data/volumelens_dump/assets', exist_ok=True)

success = 0
for c in chunks:
    if c == 'r.js': continue
    dest = os.path.join('data/volumelens_dump/assets', c)
    if os.path.exists(dest) and os.path.getsize(dest) > 100:
        success += 1
        continue
    url = f"https://volumelens.com/assets/{c}"
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req) as resp:
            content = resp.read()
            with open(dest, 'wb') as out:
                out.write(content)
            success += 1
            print(f"  + {c} ({len(content)} bytes)")
    except Exception as e:
        print(f"  - Failed {c}: {e}")

print(f"Successfully collected {success}/{len(chunks)} chunks!")
