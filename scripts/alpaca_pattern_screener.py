import json
import glob
import os
import pandas as pd
import numpy as np
from scipy.signal import argrelextrema
from collections import defaultdict

def load_stock_df(file_path):
    with open(file_path) as f:
        d = json.load(f)
    candles = d.get('candles', [])
    if len(candles) < 100:
        return None
    # candles format: [date, open, high, low, close, volume]
    df = pd.DataFrame(candles, columns=['date', 'open', 'high', 'low', 'close', 'volume'])
    df['date'] = pd.to_datetime(df['date'])
    df.set_index('date', inplace=True)
    return df

def get_max_min(df, smoothing=3, window_range=5):
    smooth_prices = df['close'].rolling(window=smoothing).mean().dropna()
    local_max = argrelextrema(smooth_prices.values, np.greater)[0]
    local_min = argrelextrema(smooth_prices.values, np.less)[0]
    
    price_local_max_dt = []
    for i in local_max:
        if (i >= window_range) and (i < len(df) - window_range):
            price_local_max_dt.append(df.iloc[i-window_range:i+window_range]['close'].idxmax())
            
    price_local_min_dt = []
    for i in local_min:
        if (i >= window_range) and (i < len(df) - window_range):
            price_local_min_dt.append(df.iloc[i-window_range:i+window_range]['close'].idxmin())
            
    maxima = pd.DataFrame(df.loc[price_local_max_dt]['close']).rename(columns={'close': 'price'})
    maxima['type'] = 'max'
    minima = pd.DataFrame(df.loc[price_local_min_dt]['close']).rename(columns={'close': 'price'})
    minima['type'] = 'min'
    
    max_min = pd.concat([maxima, minima]).sort_index()
    # Deduplicate dates
    max_min = max_min[~max_min.index.duplicated(keep='first')]
    
    # Filter for strict alternating max/min
    alternating = []
    for dt, row in max_min.iterrows():
        if not alternating:
            alternating.append((dt, row['price'], row['type']))
        else:
            prev_dt, prev_price, prev_type = alternating[-1]
            if row['type'] != prev_type:
                alternating.append((dt, row['price'], row['type']))
            else:
                # If same type, keep the more extreme one
                if row['type'] == 'max' and row['price'] > prev_price:
                    alternating[-1] = (dt, row['price'], row['type'])
                elif row['type'] == 'min' and row['price'] < prev_price:
                    alternating[-1] = (dt, row['price'], row['type'])
                    
    alt_df = pd.DataFrame(alternating, columns=['date', 'price', 'type']).set_index('date')
    return alt_df

def find_patterns(df, alt_df):
    patterns = []
    if len(alt_df) < 5:
        return patterns
        
    for i in range(5, len(alt_df) + 1):
        window = alt_df.iloc[i-5:i]
        dates = list(window.index)
        prices = list(window['price'])
        types = list(window['type'])
        
        # We need dates in 2026
        if dates[-1].strftime('%Y') < '2026':
            continue
            
        a, b, c, d, e = prices
        da, db, dc, dd, de = dates
        
        # 1. INVERSE HEAD & SHOULDERS (IHS)
        # Types must be: min, max, min, max, min
        if types == ['min', 'max', 'min', 'max', 'min']:
            # C (Head) lowest: c < a and c < e
            # A and E (Shoulders): a < b and e < d
            # Neckline equality: abs(b - d) <= mean(b, d) * 0.03 (within 3%)
            # Head depth: at least 5% below neckline
            neck_avg = (b + d) / 2.0
            if (c < a) and (c < e) and (abs(b - d) <= neck_avg * 0.03):
                head_depth = (neck_avg - c) / neck_avg
                if head_depth >= 0.06: # at least 6% head depth
                    # Check breakout bar after e
                    post_e = df.loc[de:]
                    if len(post_e) > 1:
                        # find first close > max(b, d)
                        neck_line = max(b, d)
                        break_bars = post_e[post_e['close'] > neck_line]
                        if len(break_bars) > 0:
                            break_bar = break_bars.iloc[0]
                            break_dt = break_bars.index[0]
                            # Breakout within 25 days of Right Shoulder
                            days_diff = (break_dt - de).days
                            if 1 <= days_diff <= 35:
                                patterns.append({
                                    'type': 'Inverse Head & Shoulders',
                                    'points': {
                                        'A (Left Shoulder)': (da.strftime('%Y-%m-%d'), round(a, 2)),
                                        'B (Left Neckline)': (db.strftime('%Y-%m-%d'), round(b, 2)),
                                        'C (Head)': (dc.strftime('%Y-%m-%d'), round(c, 2)),
                                        'D (Right Neckline)': (dd.strftime('%Y-%m-%d'), round(d, 2)),
                                        'E (Right Shoulder)': (de.strftime('%Y-%m-%d'), round(e, 2))
                                    },
                                    'neckline': round(neck_line, 2),
                                    'head_depth_pct': round(head_depth * 100, 1),
                                    'break_date': break_dt.strftime('%Y-%m-%d'),
                                    'break_close': round(break_bar['close'], 2),
                                    'days_to_break': days_diff
                                })
                                
        # 2. DOUBLE BOTTOM ('W')
        # Types: min, max, min
        # Can check sub-window of 3: c, d, e
        if types[2:] == ['min', 'max', 'min']:
            l1, p, l2 = prices[2], prices[3], prices[4]
            dl1, dp, dl2 = dates[2], dates[3], dates[4]
            if abs(l1 - l2) <= min(l1, l2) * 0.025: # within 2.5%
                depth = (p - min(l1, l2)) / min(l1, l2)
                if depth >= 0.08:
                    post_l2 = df.loc[dl2:]
                    break_bars = post_l2[post_l2['close'] > p]
                    if len(break_bars) > 0:
                        break_dt = break_bars.index[0]
                        if 1 <= (break_dt - dl2).days <= 30:
                            patterns.append({
                                'type': 'Double Bottom (W)',
                                'points': {
                                    'L1 (Bottom 1)': (dl1.strftime('%Y-%m-%d'), round(l1, 2)),
                                    'P (Neckline)': (dp.strftime('%Y-%m-%d'), round(p, 2)),
                                    'L2 (Bottom 2)': (dl2.strftime('%Y-%m-%d'), round(l2, 2))
                                },
                                'neckline': round(p, 2),
                                'depth_pct': round(depth * 100, 1),
                                'break_date': break_dt.strftime('%Y-%m-%d'),
                                'break_close': round(break_bars.iloc[0]['close'], 2),
                                'days_to_break': (break_dt - dl2).days
                            })
                            
    return patterns

if __name__ == '__main__':
    stock_files = glob.glob('data/ohlcv_3y/*.json')
    print(f'Total stock files: {len(stock_files)}')
    
    ihs_results = []
    w_results = []
    
    for fpath in stock_files:
        sym = os.path.basename(fpath).replace('.json', '')
        try:
            df = load_stock_df(fpath)
            if df is None: continue
            alt_df = get_max_min(df, smoothing=3, window_range=5)
            pats = find_patterns(df, alt_df)
            for p in pats:
                p['sym'] = sym
                if p['type'] == 'Inverse Head & Shoulders':
                    ihs_results.append(p)
                elif p['type'] == 'Double Bottom (W)':
                    w_results.append(p)
        except Exception as e:
            pass
            
    print(f'Found {len(ihs_results)} Inverse Head & Shoulders patterns in 2026')
    print(f'Found {len(w_results)} Double Bottoms in 2026')
    
    # Save results to json for inspection
    with open('data/alpaca_patterns_2026.json', 'w') as f:
        json.dump({'ihs': ihs_results, 'w': w_results}, f, indent=2)
    print('Saved to data/alpaca_patterns_2026.json')
