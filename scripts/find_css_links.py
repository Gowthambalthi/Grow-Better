with open("backend_py/server.py", "r", encoding="utf-8") as f:
    code = f.read()

idx = code.find('register_dual_endpoint("/money-flow/pass"')
print(code[idx:idx+400])
