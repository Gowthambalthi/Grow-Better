import re

content = open('data/volumelens_dump/assets/OrderFlow-79MJWPzI.js', 'r', encoding='utf-8').read()

classes_to_inspect = [
    'mc2', 'mc2-top', 'hd', 'ib', 'sym', 'sn', 'nm', 'hd-ctl', 'tfc', 'livedot', 'sp',
    'mc2-watch', 'mc2-bell', 'pr', 'ltp', 'chg', 'ly', 'tile', 'lb', 'car', 'nb', 'fxi',
    'lg', 'lg1', 'lg2', 'lg-sum', 'lg-cnt', 'lg-cnt-t', 'lg-dots', 'ab', 'b-ai', 'b-eye',
    'dw', 'dw-top', 'dw-b', 'dw-ico', 'scrim', 'menu', 'pnl', 'sh', 'grab'
]

print("=== CLASS INSPECTION IN OrderFlow-79MJWPzI.js ===")
for cls in classes_to_inspect:
    # find occurrences
    pattern = rf'className:\s*\"[^\"]*\b{cls}\b[^\"]*\"'
    matches = list(re.finditer(pattern, content))
    print(f"{cls} ({len(matches)} matches)")
    for m in matches[:2]:
        start = max(0, m.start() - 60)
        end = min(len(content), m.end() + 60)
        print("  ...", content[start:end].replace('\n', ' '), "...")
