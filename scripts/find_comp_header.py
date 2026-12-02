with open('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'r', encoding='utf-8') as f:
    js = f.read()

idx = js.find('trailBack')
# look backwards for function component header
start_fn = js.rfind('function', 0, idx - 1000)
print(js[start_fn: start_fn + 500])
