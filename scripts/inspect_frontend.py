import re

def inspect_file(path, label):
    print(f"=== {label} ({path}) ===")
    with open(path, 'r', encoding='utf-8') as f:
        content = f.read()
    print("Length:", len(content))
    # Find all fetch or axios or api calls
    fetches = re.findall(r'(?:fetch|get|post)\s*\(\s*[`\'\"]([^`\'\"]+)[`\'\"]', content)
    print("Fetches / Gets:", set(fetches))
    
    # Find api strings
    api_strings = set(re.findall(r'[\'\"`](/(?:api/)?[a-zA-Z0-9_\-\/]+)[\'\"`]', content))
    filtered_apis = [s for s in api_strings if any(k in s for k in ['sector', 'money', 'flow', 'market', 'board', 'overview', 'rotation', 'coins', 'user'])]
    print("API strings:", filtered_apis)

inspect_file('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'SectorMap')
inspect_file('data/volumelens_dump/assets/MoneyFlow-DXKiMZjc.js', 'MoneyFlow')
