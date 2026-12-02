txt = open('data/volumelens_dump/assets/index-BoKXV38K.js', 'r', encoding='utf-8').read()
start = txt.find('__vite__mapDeps')
end = txt.find(');', start)
array_str = txt[start:end]
import re
deps = re.findall(r'\"([^\"]+)\"', array_str)
print("Total deps:", len(deps))
for idx in [146, 147, 148, 149, 150, 151, 152]:
    if idx < len(deps):
        print(idx, deps[idx])
