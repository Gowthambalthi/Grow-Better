import pickle
import pandas as pd
import json

with open('data/nse_bhav/delivery_daily.pkl', 'rb') as f:
    df = pickle.load(f)

print("DataFrame loaded. Columns:", df.columns)

for sym in ['INFY', 'DBL']:
    sub = df[df['SYMBOL'] == sym].sort_values('date').tail(20)
    print(f"\n--- {sym} (Last 5 of 20 sessions) ---")
    for _, row in sub.tail(5).iterrows():
        print(f"Date: {row['date'].strftime('%d %b %Y')}, Close: {row['CLOSE_PRICE']}, Vol: {row['TTL_TRD_QNTY']}, Deliv: {row['DELIV_QTY']}, Deliv%: {row['DELIV_PER']}")
