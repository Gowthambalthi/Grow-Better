import glob, os, json, pandas as pd

bhav_files = sorted(glob.glob(os.path.join("data", "nse_bhav", "raw", "*.csv")))[-30:]
dfs = []
for f in bhav_files:
    d = pd.read_csv(f)
    d.columns = [c.strip() for c in d.columns]
    d = d[d["SYMBOL"] == "INDUSINDBK"]
    date_str = os.path.basename(f).replace("sec_bhavdata_full_", "").replace(".csv", "")
    d["DATE_STR"] = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:]}"
    d["DELIV_QTY"] = pd.to_numeric(d["DELIV_QTY"], errors="coerce").fillna(0)
    d["DELIV_PER"] = pd.to_numeric(d["DELIV_PER"], errors="coerce").fillna(0)
    dfs.append(d)

if dfs:
    df = pd.concat(dfs, ignore_index=True)
    df = df.sort_values("DATE_STR", ascending=False)
    print('Loaded INDUSINDBK rows:', len(df))
    records = []
    for _, r in df.head(5).iterrows():
        prev = float(r["PREV_CLOSE"]) if float(r["PREV_CLOSE"]) > 0 else float(r["CLOSE_PRICE"])
        pct = round((float(r["CLOSE_PRICE"]) - prev) / prev * 100, 2)
        records.append({
            "date": r["DATE_STR"],
            "traded_qty": int(r["TTL_TRD_QNTY"]),
            "delivery_qty": int(r["DELIV_QTY"]),
            "delivery_percent": float(r["DELIV_PER"]),
            "price": float(r["CLOSE_PRICE"]),
            "pct_change": pct
        })
    print(json.dumps(records, indent=2))
