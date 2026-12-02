import re
import urllib.request
import os

with open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8') as f:
    text = f.read()

# Find all chunk filenames
chunks = set(re.findall(r'["\']([a-zA-Z0-9_\-]+\-[a-zA-Z0-9_\-]{8}\.js)["\']', text))
print(f"Total dynamic chunks found: {len(chunks)}")
for c in sorted(chunks):
    print("  Chunk:", c)

# Download all chunks
for c in chunks:
    try:
        url = 'https://volumelens.com/assets/' + c
        dest = 'data/volumelens_dump/assets/' + c
        if not os.path.exists(dest):
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req) as resp:
                data = resp.read()
                with open(dest, 'wb') as out:
                    out.write(data)
                print(f"  Downloaded: {c} ({len(data)} bytes)")
    except Exception as e:
        print(f"  Error downloading {c}: {e}")
