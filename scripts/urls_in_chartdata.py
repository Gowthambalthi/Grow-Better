import re

with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    txt = f.read()

urls = re.findall(r'["\'](/(?:api/)?[a-zA-Z0-9_/?&=-]+)["\']', txt)
clean_urls = {u for u in urls if '/' in u and len(u) > 3 and not u.endswith('.js') and not u.endswith('.css')}
print('URLs in useChartData:', clean_urls)
