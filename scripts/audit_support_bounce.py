import os
import json
import numpy as np
import pandas as pd

def audit_support_bounce():
    with open('data/universe_filtered.json') as f:
        u = json.load(f)
    symbols = [s['symbol'] for s in u['stocks']]
    
    records = []
    
    for sym in symbols[:400]:
        p = f'data/ohlcv_3y/{sym}.json'
        if not os.path.exists(p):
            continue
        try:
            with open(p) as f:
                d = json.load(f)
            candles = d.get('candles', [])
            if len(candles) < 250:
                continue
            df = pd.DataFrame(candles, columns=['date', 'open', 'high', 'low', 'close', 'volume'])
            df['date'] = pd.to_datetime(df['date'])
            df = df.sort_values('date').reset_index(drop=True)
            df['vol_sma20'] = df['volume'].rolling(20).mean()
            df['ema20'] = df['close'].ewm(span=20, adjust=False).mean()
            df['ema50'] = df['close'].ewm(span=50, adjust=False).mean()
            df['ema200'] = df['close'].ewm(span=200, adjust=False).mean()
            tr = np.maximum(df['high'] - df['low'], np.maximum(np.abs(df['high'] - df['close'].shift(1)), np.abs(df['low'] - df['close'].shift(1))))
            df['atr14'] = tr.rolling(14).mean()
            
            # Simple RSI
            delta = df['close'].diff()
            gain = (delta.where(delta > 0, 0)).rolling(14).mean()
            loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
            rs = gain / (loss + 1e-9)
            df['rsi14'] = 100 - (100 / (1 + rs))
            
            n = len(df)
            for i in range(100, n - 20):
                row = df.iloc[i]
                close_p = row['close']
                open_p = row['open']
                high_p = row['high']
                low_p = row['low']
                vol = row['volume']
                vol_sma = row['vol_sma20']
                atr = row['atr14']
                
                if close_p <= open_p or (close_p - low_p)/(high_p - low_p + 1e-9) < 0.60:
                    continue
                    
                prior_window = df.iloc[max(0, i-75) : i-15]
                if len(prior_window) < 30:
                    continue
                floor_idx = prior_window['low'].idxmin()
                floor_price = prior_window.loc[floor_idx, 'low']
                
                rally_window = df.iloc[floor_idx : i]
                ceiling_price = rally_window['high'].max()
                if ceiling_price < floor_price * 1.06:
                    continue
                    
                test_low = min(row['low'], df.iloc[i-1]['low'])
                if test_low > floor_price * 1.025 or test_low < floor_price * 0.985:
                    continue
                if close_p < floor_price:
                    continue
                    
                # Forward 10 bars max return
                fwd = df.iloc[i+1 : min(n, i+16)]
                max_gain = (fwd['high'].max() - close_p) / close_p
                max_drop = (close_p - fwd['low'].min()) / close_p
                is_win = max_gain >= 0.04 and max_drop < 0.03
                
                records.append({
                    'symbol': sym,
                    'above_200ema': close_p > row['ema200'],
                    'above_50ema': close_p > row['ema50'],
                    'rsi': row['rsi14'],
                    'vol_ratio': vol / vol_sma,
                    'is_win': is_win,
                    'max_gain': max_gain,
                    'max_drop': max_drop,
                    'rally_prior_pct': (ceiling_price - floor_price) / floor_price
                })
        except:
            continue
            
    rdf = pd.DataFrame(records)
    print(f"Total bounce instances analyzed: {len(rdf)}")
    print(f"Overall win rate (hit +4% before -3%): {rdf['is_win'].mean()*100:.2f}%")
    
    print("\n--- WIN RATE BY EMA 200 REGIME ---")
    for val, grp in rdf.groupby('above_200ema'):
        print(f"Above 200 EMA = {val}: Win Rate = {grp['is_win'].mean()*100:.2f}% (Count: {len(grp)})")
        
    print("\n--- WIN RATE BY RSI AT BOUNCE ---")
    rdf['rsi_bucket'] = pd.cut(rdf['rsi'], bins=[0, 35, 45, 55, 100])
    for val, grp in rdf.groupby('rsi_bucket'):
        print(f"RSI {val}: Win Rate = {grp['is_win'].mean()*100:.2f}% (Count: {len(grp)})")
        
    print("\n--- WIN RATE BY VOLUME RATIO ---")
    rdf['vol_bucket'] = pd.cut(rdf['vol_ratio'], bins=[0, 0.8, 1.2, 2.0, 100])
    for val, grp in rdf.groupby('vol_bucket'):
        print(f"Vol Ratio {val}: Win Rate = {grp['is_win'].mean()*100:.2f}% (Count: {len(grp)})")

if __name__ == '__main__':
    audit_support_bounce()
