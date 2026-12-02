for f in ['backend_py/engine/stock_scanner.py', 'backend_py/engine/scanner_rules.py']:
    with open(f, 'r', encoding='utf-8') as fp:
        c = fp.read()
    import re
    for m in re.finditer(r'52.*high|high52|week52', c, re.IGNORECASE):
        idx = m.start()
        print(f'{f} match at {idx}:', repr(c[max(0, idx-40):min(len(c), idx+100)]))
