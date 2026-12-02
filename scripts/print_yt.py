with open('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'r', encoding='utf-8') as f:
    js = f.read()

idx = js.find('function Yt(')
print("=== function Yt ===")
print(js[idx: idx + 2500])
