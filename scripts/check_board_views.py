import re

with open('public/board.html', 'r', encoding='utf-8') as f:
    text = f.read()

views = re.findall(r'id=["\']view-([^"\']+)["\']', text)
print('Views found:', views)

navs = re.findall(r'href=["\']#([^"\']+)["\']', text)
print('Nav links found:', navs)

# Also find where switchView is called
switch_calls = re.findall(r'switchView\([\'"]([^\'"]+)[\'"]\)', text)
print('switchView calls:', set(switch_calls))
