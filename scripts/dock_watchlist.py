with open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'r', encoding='utf-8') as f:
    c = f.read()

old_xt = 'xt={left:{tabs:[],active:null}'
new_xt = 'xt={left:{tabs:[{id:"p_wl",type:"watchlist"}],active:"p_wl"}'
assert old_xt in c, "old_xt not found"
c = c.replace(old_xt, new_xt, 1)

old_init = 'if(t&&t.center?.tabs){const s={...xt,...t};'
new_init = 'if(t&&t.center?.tabs){const s={...xt,...t};if(!s.left?.tabs?.length){s.left={tabs:[{id:"p_wl",type:"watchlist"}],active:"p_wl"};}'
assert old_init in c, "old_init not found"
c = c.replace(old_init, new_init, 1)

with open('data/volumelens_dump/assets/OrderFlowV2-DqKeSL23.js', 'w', encoding='utf-8') as f:
    f.write(c)

print("Successfully patched OrderFlowV2-DqKeSL23.js to dock Watchlist on left by default.")
