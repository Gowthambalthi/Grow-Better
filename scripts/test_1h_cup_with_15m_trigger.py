import json, os, glob
import numpy as np
import pandas as pd

def build_1h_and_15m_candles(m1_file):
    with open(m1_file) as f:
        d = json.load(f)
    candles = d.get('candles', [])
    if len(candles) < 2000:
        return None, None
    
    df = pd.DataFrame(candles, columns=['datetime', 'open', 'high', 'low', 'close', 'vol'])
    df['dt'] = pd.to_datetime(df['datetime'])
    df = df.set_index('dt')
    
    # Resample to 15-min and 1-hour
    df_15m = df.resample('15min').agg({
        'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'vol': 'sum'
    }).dropna()
    
    df_1h = df.resample('1h').agg({
        'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'vol': 'sum'
    }).dropna()
    
    return df_1h, df_15m

def calculate_rsi(series, period=14):
    delta = pd.Series(series).diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / (loss + 1e-9)
    return (100 - (100 / (1 + rs))).values

print("Ready to test 1H + 15M multi-timeframe engine!")
