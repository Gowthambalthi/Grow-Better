import os

path = 'data/volumelens_dump/assets/index-BoKXV38K.js'
with open(path, 'r', encoding='utf-8') as f:
    text = f.read()

target = 'function br(e,t){return e&&e.VITE_API_URL?e.VITE_API_URL:e&&e.PROD&&t&&/^https?:$/.test(t.protocol)?t.origin:"http://localhost:5001"}'
replacement = 'function br(e,t){return t&&t.origin?t.origin:"http://localhost:4000"}'

if target in text:
    text = text.replace(target, replacement)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)
    print("SUCCESS: Updated br(e, t) in index-BoKXV38K.js")
else:
    print("WARNING: target not found")
