import urllib.request

req = urllib.request.Request('http://127.0.0.1:4000/board.html')
with urllib.request.urlopen(req, timeout=10) as r:
    html = r.read().decode('utf-8')
    print('board.html length:', len(html))
    print('Contains view-strategies:', 'id="view-strategies"' in html)
    print('Contains showdownTbody:', 'id="showdownTbody"' in html)
    print('Contains navItemStrategies:', 'id="navItemStrategies"' in html)
