import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from backend_py.engine.sector_map_engine import SectorMapEngine
import json

sm = SectorMapEngine.get_instance()
ov = sm.get_overview()

print("families:", ov["overview"].get("families"))
sectors = ov["overview"].get("sectors", [])
print(f"Total sectors: {len(sectors)}")
if sectors:
    print("First sector keys:", list(sectors[0].keys()))
    print("First sector sample:", json.dumps(sectors[0], indent=2)[:500])
