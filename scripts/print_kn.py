with open('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'r', encoding='utf-8') as f:
    js = f.read()

idx = js.find('function Kn(s,t,n,a){')
print(js[idx: idx + 3500])
