import re

with open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8') as f:
    txt = f.read()

m_deps = re.search(r'StandaloneChart-CyMofJaD\.js",__vite__mapDeps\(\[([^\]]+)\]\)', txt)
if m_deps:
    indices = [int(x.strip()) for x in m_deps.group(1).split(',')]
    map_deps = re.search(r'm\.f=\[([^\]]+)\]', txt)
    if map_deps:
        files = [x.strip().strip('"') for x in map_deps.group(1).split(',')]
        dep_files = [files[i] for i in indices if i < len(files)]
        print('CSS in dep_files:', [f for f in dep_files if f.endswith('.css')])
        print('Total deps:', len(dep_files))
else:
    print('m_deps not found')
