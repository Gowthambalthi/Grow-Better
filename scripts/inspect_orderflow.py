with open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8') as f:
    text = f.read()

print('Length of OrderFlowV2-DqKeSL23.js:', len(text))
# Find what components it renders
import re
print('Imports/Dependencies:')
print(text[:500])

print('\nRender / Return structure:')
m = text.find('return')
while m != -1:
    print('--- RETURN at', m)
    print(text[m:m+300])
    m = text.find('return', m+1)
