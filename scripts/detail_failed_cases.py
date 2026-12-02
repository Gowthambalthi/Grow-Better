import json
import pandas as pd

def inspect_failed_chart(sym, start_dt, end_dt):
    with open(f'data/ohlcv_3y/{sym}.json') as f:
        d = json.load(f)
    df = pd.DataFrame(d['candles'], columns=['date', 'open', 'high', 'low', 'close', 'volume'])
    df['date'] = pd.to_datetime(df['date'])
    sub = df[(df['date'] >= start_dt) & (df['date'] <= end_dt)].copy()
    sub['vol_sma20'] = sub['volume'].rolling(20).mean()
    print(f"\n=======================================================")
    print(f"FAILED SETUP: {sym} ({start_dt} to {end_dt})")
    print(f"=======================================================")
    for idx, r in sub.tail(15).iterrows():
        dt_str = r['date'].strftime('%Y-%m-%d')
        chg = (r['close'] - r['open']) / r['open'] * 100
        vol_ratio = r['volume'] / r['vol_sma20'] if pd.notna(r['vol_sma20']) else 1.0
        print(f"{dt_str} | O:{r['open']:8.2f} H:{r['high']:8.2f} L:{r['low']:8.2f} C:{r['close']:8.2f} ({chg:+5.2f}%) | Vol:{int(r['volume']):>9,} ({vol_ratio:4.1f}x)")

# 1. PIIND: Instant Fakeout (Bull Trap) on Union Budget day (July 22-23, 2024)
inspect_failed_chart('PIIND', '2024-06-15', '2024-07-26')

# 2. GODREJCP: Ceiling Rejection / Fakeout (July 2024)
inspect_failed_chart('GODREJCP', '2024-06-15', '2024-07-31')

# 3. ASIANPAINT: The "Failed Runner" (Up +5% then reversed - September 2024)
inspect_failed_chart('ASIANPAINT', '2024-08-01', '2024-10-05')

# 4. SBICARD: The Sluggish Drain (July 2024)
inspect_failed_chart('SBICARD', '2024-06-01', '2024-07-22')
