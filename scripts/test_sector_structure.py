with open("backend_py/engine/sector_map_engine.py", "r", encoding="utf-8") as f:
    code = f.read()

idx = code.find("def get_stock_detail")
print(code[idx+3500:idx+5500])
