with open('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'r', encoding='utf-8') as f:
    js = f.read()

idx = js.find('v==="market"&&(a==="t"&&!X')
print(js[max(0, idx - 800): idx + 200])
