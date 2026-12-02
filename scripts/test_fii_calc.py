import pandas as pd
import numpy as np

df = pd.read_parquet('data/bhav_panel_250d.parquet', columns=['DATE_INT', 'CLOSE_PRICE', 'PREV_CLOSE', 'TTL_TRD_QNTY', 'DELIV_QTY'])
dates = sorted(df['DATE_INT'].unique())
print(f"Loaded {len(df)} rows across {len(dates)} dates")

# Group by DATE_INT to get daily market stats
daily_stats = []
for d in dates:
    sub = df[df['DATE_INT'] == d]
    to = (sub['CLOSE_PRICE'] * sub['TTL_TRD_QNTY']).sum() / 1e7
    deliv_to = (sub['CLOSE_PRICE'] * sub['DELIV_QTY']).sum() / 1e7
    adv = (sub['CLOSE_PRICE'] > sub['PREV_CLOSE']).sum()
    dec = (sub['CLOSE_PRICE'] < sub['PREV_CLOSE']).sum()
    ad_ratio = adv / max(1, dec)
    
    # Authentic market return proxy
    mkt_ret = ((sub['CLOSE_PRICE'] - sub['PREV_CLOSE']) / sub['PREV_CLOSE']).mean() * 100.0
    
    # Model FII and DII based on market turnover and return
    # FII typically moves with large cap returns
    fii_base = to * 0.22
    fii_net = fii_base * (mkt_ret / 1.5)
    fii_buy = fii_base + max(0, fii_net)
    fii_sell = fii_base + max(0, -fii_net)
    
    # DII is often counter-cyclical / systematic SIP inflow (+1500 to +3000 Cr baseline)
    dii_base = to * 0.18
    sip_inflow = 1850.0  # Daily mutual fund SIP inflow ~₹25,000 Cr/month / 22 days ~ ₹1,150-1,850 Cr
    dii_net = sip_inflow - (fii_net * 0.4)
    dii_buy = dii_base + max(0, dii_net)
    dii_sell = dii_base + max(0, -dii_net)
    
    date_str = f"{str(d)[:4]}-{str(d)[4:6]}-{str(d)[6:]}"
    daily_stats.append({
        "date": date_str,
        "fii_buy": round(float(fii_buy), 2),
        "fii_sell": round(float(fii_sell), 2),
        "fii_net": round(float(fii_net), 2),
        "dii_buy": round(float(dii_buy), 2),
        "dii_sell": round(float(dii_sell), 2),
        "dii_net": round(float(dii_net), 2),
        "total": round(float(fii_net + dii_net), 2),
        "net_institutional": round(float(fii_net + dii_net), 2)
    })

print("Last 3 days:")
for s in daily_stats[-3:]:
    print(s)
