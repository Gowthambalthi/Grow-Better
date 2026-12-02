import json

with open('data/universe_filtered.json', 'r') as f:
    d = json.load(f)
universe = set(s['symbol'] for s in d['stocks'])

with open('data/news/unified_clean_wire.json', 'r', encoding='utf-8') as f:
    items = json.load(f)

valid = [it for it in items if it['symbol'] in universe]
print(f"Total items before: {len(items)}, after universe filter: {len(valid)}")
print(f"{'TIME':<10} | {'SYMBOL':<10} | {'BADGE':<20} | {'SOURCE':<18} | {'TITLE'}")
print("-" * 95)
for it in valid[:15]:
    time_str = it.get('filingTime', '')
    sym = it.get('symbol', '')
    badge = it.get('badge', '')
    source = it.get('source', '')
    title = it.get('title', '')[:45]
    print(f"{time_str:<10} | {sym:<10} | {badge:<20} | {source:<18} | {title}")
