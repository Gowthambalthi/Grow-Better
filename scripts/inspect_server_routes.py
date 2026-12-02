with open('backend_py/server.py', 'r', encoding='utf-8') as f:
    c = f.read()

idx = c.find('register_dual_endpoint("/catalysts/overnight"')
print(c[idx:idx+600])
