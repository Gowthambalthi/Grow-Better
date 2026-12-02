import re

s = open('backend_py/server.py', 'r', encoding='utf-8').read()
matches = re.findall(r'@app\.(?:get|post)\(["\']([^"\']+)["\']', s)
for m in sorted(set(matches)):
    if any(k in m for k in ['top-movers', 'gainers', 'losers', 'pulse', 'angel']):
        print(m)
