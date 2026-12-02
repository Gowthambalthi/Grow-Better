import os, re

def inspect_file(filename, patterns):
    path = os.path.join('data/volumelens_dump/assets', filename)
    if not os.path.exists(path):
        print(f"File not found: {filename}")
        return
    content = open(path, 'r', encoding='utf-8', errors='ignore').read()
    print(f"\n=================== {filename} ({len(content)/1024:.1f} KB) ===================")
    for pat in patterns:
        m = re.findall(pat, content)
        print(f"Pattern {pat[:30]} -> {len(m)} matches")
        for match in list(set(m))[:10]:
            print("  *", match)

inspect_file('useNavShell-CvdIf-RE.js', [r'["\'](/[^"\']+)["\']', r'label:\s*["\']([^"\']+)["\']', r'title:\s*["\']([^"\']+)["\']'])
inspect_file('useMentorEverywhere-5xsHLcnG.js', [r'["\']([^"\']{5,60})["\']'])
inspect_file('ChartViewer-DaFtDjoR.js', [r'["\'](/[^"\']+)["\']', r'["\']([A-Za-z0-9\s]{4,30})["\']'])
inspect_file('CustomScanner-ReHwZ8FH.js', [r'["\'](/[^"\']+)["\']', r'name:\s*["\']([^"\']+)["\']', r'label:\s*["\']([^"\']+)["\']'])
