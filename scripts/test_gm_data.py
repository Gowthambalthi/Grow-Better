import sys
sys.path.insert(0, '.')
from backend_py.engine.global_markets_engine import GlobalMarketsEngine

gm = GlobalMarketsEngine.get_instance()
data = gm.get_global_markets_data()
for item in data["data"]["items"]:
    print(f"ID: {item['id']}, Name: {item['name']}, Price: {item['price']}, Change: {item['change']}, %: {item['pChange']}, State: {item['state']}")
