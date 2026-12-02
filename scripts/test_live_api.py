import urllib.request, json

res = urllib.request.urlopen('http://localhost:4000/api/scalping/catalysts')
data = json.loads(res.read().decode())
all_filings = data.get('allFilings', [])
print(f"✅ allFilings returned {len(all_filings)} items!")
print(f"{'TIME':<10} | {'SYMBOL':<10} | {'BADGE':<18} | {'SOURCE':<18} | {'TITLE'}")
print("-" * 95)
for f in all_filings[:15]:
    t = f.get('filingTime', '')
    s = f.get('symbol', '')
    b = f.get('badge', '')
    src = f.get('source', '')
    title = f.get('title', '')[:45]
    print(f"{t:<10} | {s:<10} | {b:<18} | {src:<18} | {title}")
