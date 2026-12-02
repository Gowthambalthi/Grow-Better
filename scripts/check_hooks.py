import re

with open('data/volumelens_dump/assets/useChartData-CYeGNGEf.js', 'r', encoding='utf-8') as f:
    content = f.read()

# Let's find definition of Qs (exported as u), Zs (exported as d), Yt (exported as g)
# export{gu as B,wv as C,pu as D,iy as F,wb as I,C0 as L,_v as N,Ls as O,yv as P,Cs as a,_d as b,Q0 as c,Su as d,Ps as e,mu as f,qm as g,J0 as h,vd as i,ey as j,Pl as k,vv as l,wl as m,Z0 as n,bv as o,kb as p,mv as q,ny as r,Gh as s,Tv as u,sy as w};
# Notice:
# u is Tv (useChartData hook!)
# d is Su (isMarketOpen check!)
# g is qm
# L is C0
# C is wv
# N is _v

for name in ['Tv', 'Su', 'qm', 'C0', 'wv', '_v']:
    pattern = rf'(function\s+{name}\b|const\s+{name}\b|let\s+{name}\b)'
    m = re.search(pattern, content)
    if m:
        pos = m.start()
        print(f"=== {name} at {pos} ===")
        print(content[pos:pos+400])
        print("\n")
