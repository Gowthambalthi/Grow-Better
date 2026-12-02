import math

def Ws(s, t, n):
    return max(t, min(n, s))

def Le(s, t, n=0):
    a = [c for c in s.values() if c is not None and math.isfinite(c)]
    o = t if math.isfinite(t) else 0
    if not a:
        print("ERROR: a is EMPTY in Le!")
        return {'lo': -10, 'hi': 10}
    l = min(o, *a)
    r = max(o + (n or 0) + 1, *a)
    if r - l < 6:
        c = (r + l) / 2
        l = c - 3
        r = c + 3
    i = (r - l) * 0.13
    return {'lo': l - i, 'hi': r + i * 1.4}

def Is(s, t, n):
    return n['B'] - (Ws(s, t['lo'], t['hi']) - t['lo']) / (t['hi'] - t['lo']) * (n['B'] - n['T'])

def In(s, t):
    n = sum(len(o['members']) + 0.7 for o in s) or 1
    a = t['L']
    res = []
    for o in s:
        l = (len(o['members']) + 0.7) / n * (t['R'] - t['L'])
        res.append({'id': o['id'], 'name': o['name'], 'members': o['members'], 'x0': a, 'x1': a + l})
        a += l
    return res

def En(s, t, n=False):
    a = math.sqrt(s / t) if t > 0 and s > 0 else 0
    return 13 + 14 * a if n else 24 + 32 * a

import sys, os
sys.path.insert(0, os.path.abspath('.'))
from backend_py.engine.sector_map_engine import SectorMapEngine
sm = SectorMapEngine.get_instance()
ov = sm.get_overview()["overview"]

t = "m"
period = t
rect = {'L': 128, 'R': 1000 - 26, 'T': 104, 'B': 600 - 112}

# Bs(i, q, t)
def Bs(s, snap_idx, period_key):
    a = {}
    for o in s.get('sectors', []):
        snaps = o.get('snaps', [])
        a[o['id']] = snaps[snap_idx].get(period_key) if snap_idx < len(snaps) else None
    return a

bench_snaps = ov['bench']['snaps']
snap_idx = len(ov['weeks']) - 1 # latest week = 2
values = Bs(ov, snap_idx, t)
print("values from Bs:", values)

domain = Le(values, bench_snaps[snap_idx].get(t, 0), ov['running'].get(t, 0))
print("domain:", domain)

zones = In(ov['families'], rect)
print("zones count:", len(zones))

sizes = {W['id']: (0 if W.get('kind') == 'theme' else W.get('wt', 1)) for W in ov['sectors']}
v = max([0] + [val for val in sizes.values() if math.isfinite(val)])

nodes = []
for M in zones:
    d = len(M['members'])
    for A, sid in enumerate(M['members']):
        D = values.get(sid)
        if D is None or not math.isfinite(D):
            print("SKIPPING member:", sid, "D is:", D)
            continue
        j = M['x0'] + (A + 0.85) / (d + 0.7) * (M['x1'] - M['x0'])
        r = En(sizes.get(sid, 0), v, False)
        y = Is(D, domain, rect)
        nodes.append({'id': sid, 'family': M['id'], 'x': j, 'y': y, 'r': r})

print("Nodes count successfully created:", len(nodes))
for node in nodes[:3]:
    print(" Node:", node)
