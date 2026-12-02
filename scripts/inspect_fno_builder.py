import re

for p in ["data/volumelens_dump/assets/FnOStrategyBuilder-Dt8vNdsz.js", "data/volumelens_dump/assets/StrategyBuilder-CmGNnUxg.js"]:
    with open(p, "r", encoding="utf-8", errors="ignore") as f:
        text = f.read()
    print(f"=== {p} ===")
    matches = re.findall(r'["\'](/(?:api/|fno/|desks/|chart/|market/)[^"\']+)["\']', text)
    for m in sorted(set(matches)):
        print("  ", m)
    
    # Also find any other http / axios calls
    axios_calls = re.findall(r'(?:\.get|\.post|\.put|\.delete)\(\s*[`"\']([^`"\']+)[`"\']', text)
    print("Axios/fetch calls:")
    for a in sorted(set(axios_calls)):
        print("  ", a)
