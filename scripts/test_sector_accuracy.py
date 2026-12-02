with open("backend_py/engine/sector_map_engine.py", "r", encoding="utf-8") as f:
    lines = f.readlines()

for i in range(320, 370):
    if i < len(lines):
        print(f"{i+1}: {lines[i]}", end="")
