import json

targets = [
    ("MASTEK", "2024-08-22"),
    ("WELSPUNLIV", "2025-12-01"),
    ("JYOTICNC", "2026-08-04"),
    ("ORIENTHOT", "2024-05-06"),
    ("CHENNPETRO", "2025-10-07"),
    ("KROSS", "2026-02-17"),
    ("ASTRAZEN", "2025-11-04"),
    ("SHREEPUSHK", "2026-07-07"),
    ("LODHA", "2025-06-09"),
    ("ATGL", "2025-06-11")
]

for sym, e_date in targets:
    with open(f"data/ohlcv_3y/{sym}.json") as fp:
        candles = json.load(fp)['candles']
    dates = [c[0][:10] for c in candles]
    if e_date not in dates: continue
    idx = dates.index(e_date)
    # Print the colors of candles: idx-2, idx-1 (signal), idx (entry), idx+1, idx+2, idx+3, idx+4
    # Color is 'G' if C>=O else 'R'
    sub = candles[idx-4 : idx+5]
    colors = "".join(['G' if c[4]>=c[1] else 'R' for c in sub])
    print(f"{sym:12} around entry ({e_date}): colors={colors}")
