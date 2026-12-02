with open('backend_py/engine/deepview_engine.py', 'r', encoding='utf-8') as f:
    text = f.read()

old_stock_info = '''        stock_info = {
            "exchange": "NSE",
            "name": prof["name"],
            "sector": prof["sector"],
            "about": prof["about"],
            "marketCap": mcap_formatted,
            "market_cap": mcap_formatted,
            "faceValue": "10",
            "pe": prof["pe"],
            "pe_ratio": prof["pe"],
            "fiftyTwoWeekLow": prof["fiftyTwoWeekLow"],
            "fiftyTwoWeekHigh": prof["fiftyTwoWeekHigh"],'''

new_stock_info = '''        fifty_low = min(float(prof.get("fiftyTwoWeekLow", ltp * 0.75)), round(ltp * 0.88, 2))
        fifty_high = max(float(prof.get("fiftyTwoWeekHigh", ltp * 1.25)), round(ltp * 1.08, 2))

        stock_info = {
            "exchange": "NSE",
            "name": prof["name"],
            "sector": prof["sector"],
            "about": prof["about"],
            "marketCap": mcap_formatted,
            "market_cap": mcap_formatted,
            "faceValue": "10",
            "pe": prof["pe"],
            "pe_ratio": prof["pe"],
            "fiftyTwoWeekLow": fifty_low,
            "fiftyTwoWeekHigh": fifty_high,'''

if old_stock_info in text:
    text = text.replace(old_stock_info, new_stock_info)
    with open('backend_py/engine/deepview_engine.py', 'w', encoding='utf-8') as f:
        f.write(text)
    print("Updated 52W range calculation in deepview_engine.py")
else:
    print("Could not find old_stock_info")
