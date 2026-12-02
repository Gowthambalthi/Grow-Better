import re

with open('public/board.html', 'r', encoding='utf-8') as f:
    text = f.read()

matches = re.findall(r'<[a-z]+[^>]+id=["\']view-strategies["\']', text)
print('view-strategies elements:', matches)

nav_matches = re.findall(r'<a[^>]+strategies[^>]*>', text, re.IGNORECASE)
print('strategies nav links:', nav_matches)
