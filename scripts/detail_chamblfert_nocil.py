import json
import pandas as pd

def inspect_stock_candles(sym, start_dt, end_dt):
    with open(f'data/ohlcv_3y/{sym}.json') as f:
        d = json.load(f)
    df = pd.DataFrame(d['candles'], columns=['date', 'open', 'high', 'low', 'close', 'volume'])
    df['date'] = pd.to_datetime(df['date'])
    sub = df[(df['date'] >= start_dt) & (df['date'] <= end_dt)].copy()
    sub['vol_sma20'] = sub['volume'].rolling(20).mean()
    print(f"\n=======================================================")
    print(f"FAILED SETUP: {sym} ({start_dt} to {end_dt})")
    print(f"=======================================================")
    for idx, r in sub.head(12).iterrows():
        dt_str = r['date'].strftime('%Y-%m-%d')
        chg = (r['close'] - r['open']) / r['open'] * 100
        vol_ratio = r['volume'] / r['vol_sma20'] if pd.notna(r['vol_sma20']) else 1.0
        print(f"{dt_str} | O:{r['open']:8.2f} H:{r['high']:8.2f} L:{r['low']:8.2f} C:{r['close']:8.2f} ({chg:+5.2f}%) | Vol:{int(r['volume']):>9,} ({vol_ratio:4.1f}x)")

# CHAMBLFERT Oct 2024
inspect_stock_candles('CHAMBLFERT', '2024-09-25', '2024-10-25')

# NOCIL Oct 2024
inspect_stock_candles('NOCIL', '2024-10-10', '2024-10-31')

# GODREJIND Dec 2024
inspect_stock_candles('GODREJIND', '2024-12-12', '2025-01-20')
