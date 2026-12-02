import sys, os
sys.path.insert(0, os.path.abspath("."))
import json
import pandas as pd

# Load constituent lists
n50_df = pd.read_csv("data/ind_nifty50list.csv")
n50_syms = set(n50_df["Symbol"].str.strip().str.upper())

n_next50_df = pd.read_csv("data/ind_niftynext50list.csv")
n_next50_syms = set(n_next50_df["Symbol"].str.strip().str.upper())

mid150_df = pd.read_csv("data/ind_niftymidcap150list.csv")
mid150_syms = set(mid150_df["Symbol"].str.strip().str.upper())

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

print("NIFTY 50:", len(n50_syms))
print("NIFTY NEXT 50:", len(n_next50_syms))
print("NIFTY MIDCAP 150:", len(mid150_syms))
print("NIFTY SMLCAP 250:", len(sml250_syms))
print("NIFTY 500:", len(n500_syms))
print("FNO:", len(fno_syms))
