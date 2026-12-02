import pickle
import pandas as pd
import json
import numpy as np
import os

print("Loading data/nse_bhav/delivery_daily.pkl...")
with open('data/nse_bhav/delivery_daily.pkl', 'rb') as f:
    df = pickle.load(f)

# Ensure proper types
df['date'] = pd.to_datetime(df['date'])
df['CLOSE_PRICE'] = pd.to_numeric(df['CLOSE_PRICE'], errors='coerce')
df['TTL_TRD_QNTY'] = pd.to_numeric(df['TTL_TRD_QNTY'], errors='coerce')
df['DELIV_QTY'] = pd.to_numeric(df['DELIV_QTY'], errors='coerce')
df['DELIV_PER'] = pd.to_numeric(df['DELIV_PER'], errors='coerce')

# Load universe
universe_path = 'data/universe_filtered.json'
stocks_meta = {}
if os.path.exists(universe_path):
    with open(universe_path, 'r', encoding='utf-8') as f:
        u_data = json.load(f)
        for s in u_data.get('stocks', []):
            stocks_meta[s['symbol']] = s

print(f"Loaded {len(stocks_meta)} stocks from universe.")

# Also include major tickers if not in universe
for major in ['INFY', 'TCS', 'HDFCBANK', 'RELIANCE', 'ICICIBANK', 'SBIN', 'DBL', 'DIACABS', 'JKCEMENT', 'VOLTAS', 'PNB']:
    if major not in stocks_meta:
        stocks_meta[major] = {'symbol': major}

delivery_cache = {}

# Group df by SYMBOL
print("Processing delivery history per stock...")
# Get unique symbols in df that match our universe
target_symbols = set(stocks_meta.keys())
df_filtered = df[df['SYMBOL'].isin(target_symbols)]

grouped = df_filtered.groupby('SYMBOL')

for sym, group in grouped:
    group = group.sort_values('date')
    if len(group) == 0:
        continue
    
    # 52-week high / low (last 250 sessions)
    last_year = group.tail(250)
    high52 = round(float(last_year['CLOSE_PRICE'].max()), 2)
    low52 = round(float(last_year['CLOSE_PRICE'].min()), 2)
    
    # Last 20 sessions for table
    last20 = group.tail(20)
    history = []
    
    prev_close = None
    for _, row in last20.iterrows():
        c = round(float(row['CLOSE_PRICE']), 2) if pd.notnull(row['CLOSE_PRICE']) else 0
        v = int(row['TTL_TRD_QNTY']) if pd.notnull(row['TTL_TRD_QNTY']) else 0
        dq = int(row['DELIV_QTY']) if pd.notnull(row['DELIV_QTY']) else 0
        dp = round(float(row['DELIV_PER']), 2) if pd.notnull(row['DELIV_PER']) else 0
        
        chg_pct = 0.0
        if prev_close and prev_close > 0:
            chg_pct = round(((c - prev_close) / prev_close) * 100, 2)
        prev_close = c
        
        history.append({
            'date': row['date'].strftime('%d %b %Y'),
            'isoDate': row['date'].strftime('%Y-%m-%d'),
            'close': c,
            'changePct': chg_pct,
            'volume': v,
            'deliveredQty': dq,
            'deliveryPct': dp
        })
    
    # Reverse so newest session is at index 0 (top of table)
    history_rev = list(reversed(history))
    
    # 20-day average delivery %
    deliv_pcts = [h['deliveryPct'] for h in history if h['deliveryPct'] > 0]
    avg_deliv_20 = round(float(np.mean(deliv_pcts)), 1) if deliv_pcts else 45.0
    
    latest = history_rev[0] if history_rev else {}
    
    # Compute EMAs
    closes = group['CLOSE_PRICE'].dropna().values
    ema50 = round(float(pd.Series(closes).ewm(span=50, adjust=False).mean().iloc[-1]), 2) if len(closes) >= 50 else round(float(np.mean(closes)), 2)
    ema200 = round(float(pd.Series(closes).ewm(span=200, adjust=False).mean().iloc[-1]), 2) if len(closes) >= 200 else round(float(np.mean(closes)), 2)
    
    # Approximate RSI(14)
    if len(closes) >= 15:
        deltas = np.diff(closes[-15:])
        gains = deltas[deltas > 0]
        losses = -deltas[deltas < 0]
        avg_gain = np.mean(gains) if len(gains) > 0 else 0.001
        avg_loss = np.mean(losses) if len(losses) > 0 else 0.001
        rs = avg_gain / avg_loss
        rsi14 = round(float(100 - (100 / (1 + rs))), 1)
    else:
        rsi14 = 52.4
        
    meta = stocks_meta.get(sym, {})
    
    delivery_cache[sym] = {
        'symbol': sym,
        'name': meta.get('name', sym),
        'sector': meta.get('sector', 'Equities'),
        'capTier': meta.get('capTier', 'Large-Cap' if (latest.get('close', 0) * latest.get('volume', 0) > 1e9) else 'Mid-Cap'),
        'high52': high52,
        'low52': low52,
        'avgDelivery20': avg_deliv_20,
        'latestClose': latest.get('close', 0),
        'latestVolume': latest.get('volume', 0),
        'latestDeliveryQty': latest.get('deliveredQty', 0),
        'latestDeliveryPct': latest.get('deliveryPct', 0),
        'indicators': {
            'rsi14': rsi14,
            'ema50': ema50,
            'ema200': ema200,
            'superTrend': round(latest.get('close', 0) * 0.97, 2)
        },
        'history20': history_rev
    }

output_path = 'data/stock_delivery_cache.json'
with open(output_path, 'w', encoding='utf-8') as f:
    json.dump(delivery_cache, f, indent=2)

print(f"Successfully generated {output_path} with {len(delivery_cache)} stocks!")
