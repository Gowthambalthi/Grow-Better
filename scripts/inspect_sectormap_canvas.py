with open('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'r', encoding='utf-8') as f:
    js = f.read()

idx = 29919
snippet = js[max(0, idx - 2000): min(len(js), idx + 2000)]
print("=== SNIPPET AROUND 29919 ===")
print(snippet)
