with open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8') as f:
    c = f.read()

old_s = 'left:236,right:330'
new_s = 'left:340,right:330'
if old_s in c:
    c = c.replace(old_s, new_s, 1)

with open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'w', encoding='utf-8') as f:
    f.write(c)

print("Updated default Watchlist left width to 340px.")
