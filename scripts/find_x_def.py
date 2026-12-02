with open('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'r', encoding='utf-8') as f:
    js = f.read()

idx = js.find('v==="market"&&(a==="t"&&!X')
start_scope = js.rfind('function', 0, idx - 500)
print(js[start_scope: idx])
