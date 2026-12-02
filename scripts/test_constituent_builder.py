import sys, os
sys.path.insert(0, os.path.abspath("."))
import json
import pandas as pd

# 1. Broad Market
n50_df = pd.read_csv("data/ind_nifty50list.csv")
n50_syms = set(n50_df["Symbol"].str.strip().str.upper())

n_next50_df = pd.read_csv("data/ind_niftynext50list.csv")
n_next50_syms = set(n_next50_df["Symbol"].str.strip().str.upper())

mid150_df = pd.read_csv("data/ind_niftymidcap150list.csv")
mid150_syms = set(mid150_df["Symbol"].str.strip().str.upper())
mid100_syms = set(mid150_df["Symbol"].head(100).str.strip().str.upper())

sml250_df = pd.read_csv("data/ind_niftysmallcap250list.csv")
sml250_syms = set(sml250_df["Symbol"].str.strip().str.upper())

n500_syms = n50_syms | n_next50_syms | mid150_syms | sml250_syms

fno_syms = set()
master_path = os.path.join(".freebuff", "angel_master.json")
if os.path.exists(master_path):
    with open(master_path, "r", encoding="utf-8") as f:
        master = json.load(f)
    for item in master:
        if item.get("exch_seg") == "NFO" and item.get("instrumenttype") in ("OPTSTK", "FUTSTK"):
            name = item.get("name")
            if name and not name.endswith("TEST") and len(name) > 1 and not name.startswith("0"):
                fno_syms.add(name)

# 2. Sectoral Mapping from symbol_industry_map.json and official lists
sim_path = os.path.join("data", "symbol_industry_map.json")
with open(sim_path, "r", encoding="utf-8") as f:
    sim_data = json.load(f)

# Combine with all 1006 stocks from universe
with open(os.path.join("data", "universe_filtered.json"), "r") as f:
    u = json.load(f)
all_stocks = set(s["symbol"] for s in u["stocks"])

# Define Sectoral sets
psu_banks = {
    "SBIN", "PNB", "CANBK", "UNIONBANK", "BANKBARODA", "BANKINDIA", 
    "MAHABANK", "INDIANB", "IOB", "UCOBANK", "CENTRALBK", "PSB"
}
pvt_banks = {
    "HDFCBANK", "ICICIBANK", "AXISBANK", "KOTAKBANK", "INDUSINDBK", 
    "FEDERALBNK", "IDFCFIRSTB", "AUBANK", "BANDHANBNK", "RBLBANK", 
    "CUB", "CSBBANK", "DCBBANK", "KARURVYSYA", "SOUTHBANK", "YESBANK",
    "J&KBANK"
}
banks = psu_banks | pvt_banks

fin_services = banks | {
    "BAJFINANCE", "BAJAJFINSV", "CHOLAFIN", "SHRIRAMFIN", "MUTHOOTFIN",
    "PFC", "RECLTD", "SBICARD", "HDFCLIFE", "SBILIFE", "ICICIPRULI", 
    "ICICIGI", "LICI", "POONAWALLA", "M&MFIN", "SUNDARMFIN", "CREDITACC",
    "MANAPPURAM", "IIFL", "GEOJITFSL", "MOTILALOFS", "ANGELONE", "ANANDRATHI",
    "360ONE", "CRISIL", "BSE", "MCX", "CAMSI", "KFINTECH"
}

defence_syms = {
    "HAL", "BEL", "MAZDOCK", "BDL", "COCHINSHIP", "SOLARINDS", "BHEL", 
    "MTARTECH", "PARAS", "GRSE", "DATAPATTNS", "ASTRAMICRO", "ZENITHEXPO",
    "MIDHANI", "DYNAMATECH", "DCXINDIA", "AVANTEL"
}

# Auto-classify each universe stock by sector
it_syms = set()
pharma_syms = set()
auto_syms = set()
fmcg_syms = set()
metal_syms = set()
energy_syms = set()
oil_gas_syms = set()
realty_syms = set()
media_syms = set()
durables_syms = set()
infra_syms = set()
consumption_syms = set()
commodities_syms = set()

for sym in all_stocks:
    ind = sim_data.get(sym, "").lower()
    
    # IT
    if any(k in ind for k in ["information technology", "software", "computer", "it ", "tech"]) or sym in ["TCS", "INFY", "HCLTECH", "WIPRO", "TECHM", "LTIM", "PERSISTENT", "COFORGE", "MPHASIS", "OFSS", "LTTS", "KPITTECH", "TATAELXSI", "CYIENT"]:
        it_syms.add(sym)
    
    # Pharma
    if any(k in ind for k in ["pharma", "health", "hospital", "drug", "medic"]) or sym in ["SUNPHARMA", "DRREDDY", "CIPLA", "DIVISLAB", "LUPIN", "APOLLOHOSP", "MAXHEALTH", "AUROPHARMA", "BIOCON", "TORNTPHARM", "ZYDUSLIFE", "ALKEM", "MANKIND"]:
        pharma_syms.add(sym)
        
    # Auto
    if any(k in ind for k in ["automobile", "auto", "vehicle", "tyre", "ancillary", "scooter"]) or sym in ["MARUTI", "M&M", "TATAMOTORS", "BAJAJ-AUTO", "HEROMOTOCO", "EICHERMOT", "TVSMOTOR", "ASHOKLEY", "BHARATFORG", "BALKRISIND", "MRF", "BOSCHLTD", "MOTHERSON"]:
        auto_syms.add(sym)
        
    # FMCG
    if any(k in ind for k in ["fmcg", "food", "beverage", "personal", "tobacco", "sugar", "consumer goods"]) or sym in ["ITC", "HINDUNILVR", "NESTLEIND", "BRITANNIA", "TATACONSUM", "DABUR", "GODREJCP", "MARICO", "COLPAL", "VBL", "RADICO", "UBL"]:
        fmcg_syms.add(sym)
        
    # Metal
    if any(k in ind for k in ["metal", "mining", "steel", "aluminium", "copper", "iron", "zinc"]) or sym in ["TATASTEEL", "JSWSTEEL", "HINDALCO", "JINDALSTEL", "VEDL", "NMDC", "NATIONALUM", "SAIL", "HINDZINC", "APLAPOLLO"]:
        metal_syms.add(sym)
        
    # Energy & Oil/Gas
    if any(k in ind for k in ["oil", "gas", "power", "energy", "petro", "refin", "fuel"]) or sym in ["RELIANCE", "ONGC", "NTPC", "POWERGRID", "BPCL", "IOC", "HPCL", "COALINDIA", "GAIL", "TATAPOWER", "ADANIGREEN", "ADANIENSOL", "ADANIPOWER", "CHENNPETRO", "PETRONET", "NHPC", "SJVN", "OIL", "GUJGASLTD", "IGL", "MGL"]:
        energy_syms.add(sym)
        if any(k in ind for k in ["oil", "gas", "petro", "refin", "fuel"]) or sym in ["RELIANCE", "ONGC", "BPCL", "IOC", "HPCL", "GAIL", "PETRONET", "OIL", "GUJGASLTD", "IGL", "MGL", "CHENNPETRO", "AEGISCHEM", "CASTROLIND", "GULFOILLUB"]:
            oil_gas_syms.add(sym)
            
    # Realty
    if any(k in ind for k in ["realty", "real estate", "estate", "housing"]) or sym in ["DLF", "GODREJPROP", "OBEROIRLTY", "PHOENIXLTD", "BRIGADE", "PRESTIGE", "SOBHA", "SUNTECK", "ANANTRAJ", "SIGNATURE"]:
        realty_syms.add(sym)
        
    # Media
    if any(k in ind for k in ["media", "entertainment", "publication", "broadcasting", "film", "tv"]) or sym in ["ZEEL", "SUNTV", "PVRINOX", "NAZARA", "TV18BRDCST", "NETWORK18", "SAREGAMA", "TIPSINDLTD", "DISHTV", "HATHWAY"]:
        media_syms.add(sym)
        
    # Durables
    if any(k in ind for k in ["durable", "appliance", "electrical equipment", "electronics", "consumer electronics", "ceramic", "sanitaryware"]) or sym in ["TITAN", "HAVELLS", "VOLTAS", "DIXON", "CROMPTON", "BLUESTARCO", "WHIRLPOOL", "AMBER", "KAJARIACER", "BATAINDIA", "VGUARD", "ORIENTELEC", "SYRMA", "KAYNES"]:
        durables_syms.add(sym)
        
    # Infra
    if any(k in ind for k in ["telecom", "capital goods", "construction", "infra", "engineering", "electrical", "cement", "port", "services"]) or sym in ["LT", "ULTRACEMCO", "GRASIM", "ADANIPORTS", "BHEL", "BHARTIARTL", "INDUSTOWER", "GMRINFRA", "IRB", "NCC", "PNCINFRA", "KNRCON", "SIEMENS", "ABB", "CUMMINSIND", "POLYCAB", "KEI"]:
        infra_syms.add(sym)

consumption_syms = fmcg_syms | auto_syms | durables_syms | {"BHARTIARTL", "TRENT", "DMART", "APOLLOHOSP", "MAXHEALTH"}
commodities_syms = metal_syms | energy_syms | {"ULTRACEMCO", "GRASIM", "SHREECEM", "AMBUJACEM", "ACC", "DALBHARAT", "PIDILITIND", "SRF", "AARTIIND", "DEEPAKNTR", "ATUL"}

print("\n--- Summary of Index Constituent Counts ---")
print("NIFTY 50:", len(n50_syms & all_stocks))
print("NIFTY NEXT 50:", len(n_next50_syms & all_stocks))
print("NIFTY MIDCAP 100:", len(mid100_syms & all_stocks))
print("NIFTY MIDCAP 150:", len(mid150_syms & all_stocks))
print("NIFTY SMLCAP 250:", len(sml250_syms & all_stocks))
print("NIFTY 500:", len(n500_syms & all_stocks))
print("FNO:", len(fno_syms & all_stocks))
print("NIFTY BANK:", len(banks & all_stocks))
print("NIFTY FINANCIAL SERVICES:", len(fin_services & all_stocks))
print("NIFTY PVT BANK:", len(pvt_banks & all_stocks))
print("NIFTY PSU BANK:", len(psu_banks & all_stocks))
print("NIFTY IT:", len(it_syms & all_stocks))
print("NIFTY PHARMA:", len(pharma_syms & all_stocks))
print("NIFTY AUTO:", len(auto_syms & all_stocks))
print("NIFTY FMCG:", len(fmcg_syms & all_stocks))
print("NIFTY METAL:", len(metal_syms & all_stocks))
print("NIFTY ENERGY:", len(energy_syms & all_stocks))
print("NIFTY OIL & GAS:", len(oil_gas_syms & all_stocks))
print("NIFTY REALTY:", len(realty_syms & all_stocks))
print("NIFTY MEDIA:", len(media_syms & all_stocks))
print("NIFTY CONSUMER DURABLES:", len(durables_syms & all_stocks))
print("NIFTY INFRASTRUCTURE:", len(infra_syms & all_stocks))
print("NIFTY CONSUMPTION:", len(consumption_syms & all_stocks))
print("NIFTY COMMODITIES:", len(commodities_syms & all_stocks))
print("NIFTY INDIA DEFENCE:", len(defence_syms & all_stocks))
