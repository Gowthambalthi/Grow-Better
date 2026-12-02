with open("backend_py/engine/full_app_endpoints.py", "r", encoding="utf-8") as f:
    code = f.read()

idx = code.find("def api_get_order_blocks_board():")
print(code[idx:idx+1200])
