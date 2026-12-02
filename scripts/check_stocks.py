import json
with open('data/universe_filtered.json', 'r', encoding='utf-8') as f:
    univ = json.load(f)
stocks = univ.get('stocks', [])
for s in stocks:
    if s.get('symbol') in ['APLAPOLLO', 'TATASTEEL', 'SSWL']:
        print(s)
