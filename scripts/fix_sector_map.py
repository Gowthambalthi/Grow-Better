with open('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'r', encoding='utf-8') as f:
    c = f.read()

old_rz = 'const u=$?"RUNNING ZONE":`RUNNING ZONE · ${v}%+ AHEAD OF NIFTY`,O=Hn(i.nodes,w,s.measureText(u).width+4,$?10:12,r.L-($?18:44),r.R);s.fillText(u,O,w-5)'
new_rz = 'const u=$?"RUNNING ZONE":`RUNNING ZONE · ${v}%+ AHEAD OF NIFTY`;s.textAlign="right",s.fillText(u,r.R-8,w-6),s.textAlign="left"'
assert old_rz in c, "old_rz not found"
c = c.replace(old_rz, new_rz, 1)

with open('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'w', encoding='utf-8') as f:
    f.write(c)

print("Successfully patched SectorMap-CQXmqoDs.js RUNNING ZONE alignment.")
