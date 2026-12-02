with open('backend_py/engine/smart_money_engine.py', 'r', encoding='utf-8') as f:
    c = f.read()

idx = c.find('res_cons = []')
print(c[idx:idx+1500])
