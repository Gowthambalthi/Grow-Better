from backend_py.engine.market_engine import MarketEngine

me = MarketEngine.get_instance()
res = me.get_52w_high(5.0)
print("Success:", res.get("success"))
print("Total stocks:", len(res.get("stocks", [])))
if res.get("stocks"):
    first = res["stocks"][0]
    print("First stock sample:")
    for k, v in first.items():
        print(f"  {k}: {v}")
