import sys, os
sys.path.insert(0, os.path.abspath('.'))
from backend_py.engine.money_flow_engine import money_flow_engine

mf = money_flow_engine.get_board()["board"]

print("=== MONEY FLOW BOARD DATA ===")
print("sectors count:", len(mf["sectors"]))
for s in mf["sectors"][:5]:
    print(f"Sector: {s['id']}, name: {s['name']}, v: {s['v']}, p: {s['p']}, c: {s['c']}, b: {s['b']}")

print("\nstocks dict keys count:", len(mf["stocks"]))
print("order keys:", list(mf["order"].keys()))
print("order.today:", mf["order"]["today"])
print("lists keys:", list(mf["lists"].keys()))
for k, v in mf["lists"].items():
    if isinstance(v, list):
        print(f"lists.{k} (len {len(v)}):", v[:5])
    else:
        print(f"lists.{k}:", v)
