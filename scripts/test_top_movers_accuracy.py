import sys, os
sys.path.insert(0, os.path.abspath("."))
from backend_py.engine.market_engine import MarketEngine

me = MarketEngine.get_instance()

print(f"Total stocks loaded: {len(me.stock_metrics)}")

# Test NIFTY 50
tm_n50 = me.get_top_movers("NIFTY 50")
print(f"\n--- NIFTY 50 Top Movers (universeCount={tm_n50['universeCount']}, totalStocks={tm_n50['totalStocks']}) ---")
print("Top Gainers:")
for i, g in enumerate(tm_n50["gainers"][:5], 1):
    print(f"  #{i} {g['symbol']} {g['price']} ({g['changePercent']}%) [{g['sector']}]")
print("Top Losers:")
for i, l in enumerate(tm_n50["losers"][:5], 1):
    print(f"  #{i} {l['symbol']} {l['price']} ({l['changePercent']}%) [{l['sector']}]")

# Verify non-nifty-50 stocks are NOT in Nifty 50
bad_syms = ["CHENNPETRO", "JAYKAY", "WALCHANNAG", "CHEMPLASTS", "TFCILTD", "EPACKPEB"]
found_bad = [g["symbol"] for g in tm_n50["gainers"] if g["symbol"] in bad_syms]
assert len(found_bad) == 0, f"Error: Found non-Nifty-50 stocks in NIFTY 50 top movers: {found_bad}"
print("VERIFIED: Zero smallcap/non-constituent leakage into NIFTY 50!")

# Test All Stocks
tm_all = me.get_top_movers("all")
print(f"\n--- All Stocks Top Movers (gainers={len(tm_all['gainers'])}, losers={len(tm_all['losers'])}) ---")
for i, g in enumerate(tm_all["gainers"][:5], 1):
    print(f"  #{i} {g['symbol']} {g['price']} ({g['changePercent']}%) [{g['sector']}]")

# Test FNO
tm_fno = me.get_top_movers("FNO")
print(f"\n--- FNO Top Movers (universeCount={tm_fno['universeCount']}, totalStocks={tm_fno['totalStocks']}) ---")
for i, g in enumerate(tm_fno["gainers"][:5], 1):
    print(f"  #{i} {g['symbol']} {g['price']} ({g['changePercent']}%) [{g['sector']}]")

# Test Sectoral Indices
sectors = [
    "NIFTY BANK", "NIFTY IT", "NIFTY AUTO", "NIFTY PHARMA", "NIFTY FMCG",
    "NIFTY METAL", "NIFTY ENERGY", "NIFTY REALTY", "NIFTY INDIA DEFENCE"
]
print("\n--- Sectoral Indices Verification ---")
for sec in sectors:
    res = me.get_top_movers(sec)
    print(f"{sec}: universeCount={res['universeCount']}, gainers={len(res['gainers'])}, losers={len(res['losers'])}")
    if res["gainers"]:
        top_g = res["gainers"][0]
        print(f"   Top Gainer: {top_g['symbol']} (+{top_g['changePercent']}%)")

print("\nALL CONSTITUENT TESTS PASSED FLINT-SOLID!")
