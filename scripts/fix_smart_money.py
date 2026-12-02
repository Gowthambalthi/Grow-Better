with open('data/volumelens_dump/assets/OrderBlocks-D09uk4Io.js', 'r', encoding='utf-8') as f:
    c = f.read()

# 1. Switch Wt(e) from is.dark to is.light
old_wt = 'function Wt(e){return is.dark}'
new_wt = 'function Wt(e){return is.light}'
assert old_wt in c, "old_wt not found"
c = c.replace(old_wt, new_wt, 1)

# 2. Prevent LAGGING SECTOR and LEADING SECTOR from overlapping or clipping on the right
old_lbl = 'let z=I==="right"?H-C+10:H-10;z=Math.max(6,Math.min(z,s.sx1-C));const M=B?16:20;'
new_lbl = 'let z=I==="right"?10:Math.max(10,s.sx1-C-10);const M=I==="right"?(B?16:20):(B?34:40);'
assert old_lbl in c, "old_lbl not found"
c = c.replace(old_lbl, new_lbl, 1)

with open('data/volumelens_dump/assets/OrderBlocks-D09uk4Io.js', 'w', encoding='utf-8') as f:
    f.write(c)

print("Successfully patched OrderBlocks-D09uk4Io.js for light theme and non-overlapping sector labels.")
