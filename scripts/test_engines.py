import sys
import os
sys.path.insert(0, os.path.abspath('.'))
import json
from backend_py.engine.sector_map_engine import SectorMapEngine
from backend_py.engine.money_flow_engine import money_flow_engine

sm = SectorMapEngine.get_instance()
overview = sm.get_overview()
print("=== SECTOR MAP OVERVIEW KEYS ===")
print("Keys:", list(overview.keys()))
if "overview" in overview:
    print("overview['overview'] keys:", list(overview["overview"].keys()))
    print("overview['overview'] sample:", json.dumps({k: type(v).__name__ for k, v in overview["overview"].items()}))
else:
    print("WARNING: 'overview' key NOT at root!")

print("\n=== MONEY FLOW BOARD KEYS ===")
mf = money_flow_engine.get_board()
print("Keys:", list(mf.keys()))
if "board" in mf:
    print("board keys:", list(mf["board"].keys()))
    print("board summary:", json.dumps({k: type(v).__name__ for k, v in mf["board"].items()}))
