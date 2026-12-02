with open('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'r', encoding='utf-8') as f:
    js = f.read()

idx = js.find('s.fillText("NIFTY 50"')
print(js[idx: idx + 3500])
