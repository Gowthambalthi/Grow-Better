import sys, os
sys.path.insert(0, os.path.abspath('.'))
from backend_py.engine.sector_map_engine import SectorMapEngine

sm = SectorMapEngine.get_instance()
ov = sm.get_overview()["overview"]

print("=== CHECKING SECTOR OVERVIEW DATA ===")
print("sectors count:", len(ov["sectors"]))
for s in ov["sectors"]:
    print(f"Sector: {s['id']}, name: {s.get('name')}, wt: {s.get('wt')}, snaps len: {len(s.get('snaps', []))}")
    if s.get("snaps"):
        print("  snap 0:", s["snaps"][0])

print("families:", ov["families"])
print("bench snaps:", ov["bench"]["snaps"])
print("running:", ov["running"])
