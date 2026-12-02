with open('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'r', encoding='utf-8') as f:
    js = f.read()

idx = js.find('if(!i)return e.jsx("div",{className:"smap-stage-canvas",ref:p});')
print(js[idx: idx + 1200])
