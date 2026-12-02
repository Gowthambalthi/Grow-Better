import sys, os
sys.path.insert(0, os.path.abspath('.'))
from backend_py.engine.money_flow_engine import money_flow_engine

t = money_flow_engine.get_board()["board"]

# Simulate _e
def _e(t, n):
    o = None # period today
    h = n.get('sizeMode') != 'money' # True (pace)
    s = [u for u in t.get('sectors', []) if u.get('v', 0) > 0]
    
    r = t.get('order', {}).get('today', {})
    order_list = r.get('p' if h else 'v', [u['id'] for u in s])
    v_map = {uid: i for i, uid in enumerate(order_list)}
    s.sort(key=lambda u: v_map.get(u['id'], 99))
    
    x = [{
        'id': u['id'], 'name': u['name'], 'v': u['v'], 'p': u['p'], 'b': u['b'], 'c': u['c'],
        'size': (u['p'] or 0.3) if h else u['v'],
        'y': u.get('y') if h else u.get('yv'),
        'stocks': []
    } for u in s]
    
    def p(sym):
        c = t.get('stocks', {}).get(sym)
        if not c:
            return None
        return {
            'sym': sym, 'k': c['k'], 'v': c['v'], 'p': c['p'], 'b': c['b'],
            'n': c['n'], 'c': c['c'], 'p5': c.get('p5'), 'v5': c.get('v5')
        }
    
    y = t.get('lists', {})
    N = []
    R = None
    u_list = y.get('upsP' if h else 'upsV', [])
    c_list = y.get('dnsP' if h else 'dnsV', [])
    g = y.get('sum', {})
    S = [p(sym) for sym in u_list if p(sym)]
    F = [p(sym) for sym in c_list if p(sym)]
    
    if S or F:
        N = [{'sym': item['sym'], 'k': item['k'], 'g': 'up', **item} for item in S] + \
            [{'sym': item['sym'], 'k': item['k'], 'g': 'dn', **item} for item in F]
        R = {
            'up': {'n': len(S), 'net': g.get('upsP' if h else 'upsV')},
            'dn': {'n': len(F), 'net': g.get('dnsP' if h else 'dnsV')}
        }
    
    for u in N:
        u['size'] = (u.get('p') or 0.3) if h else u.get('v')
        
    return {
        'pace': h, 'sectors': x, 'stocks': N, 'groups': R
    }

model = _e(t, {'sizeMode': 'pace'})
print("=== SIMULATED MODEL ===")
print("model sectors count:", len(model['sectors']))
print("model stocks count:", len(model['stocks']))
print("model groups:", model['groups'])
print("\nFirst 5 stocks in model:")
for st in model['stocks'][:5]:
    print(st)

# Now check layout S filter:
g_set = {sec['id'] for sec in model['sectors']}
S = [st for st in model['stocks'] if st['k'] in g_set]
print("\nStocks matched to sectors (S):", len(S))
for st in S[:5]:
    print(" matched stock:", st['sym'], "k:", st['k'], "size:", st['size'])
