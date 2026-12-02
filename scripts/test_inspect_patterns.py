import json
import pandas as pd
import numpy as np

def rsi_series(series, period=14):
    delta = series.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))

def inspect_patterns(sym):
    with open(f'data/ohlcv_3y/{sym}.json') as f:
        d = json.load(f)
    df = pd.DataFrame(d['candles'], columns=['date', 'open', 'high', 'low', 'close', 'volume'])
    df['date'] = pd.to_datetime(df['date'])
    df['rsi'] = rsi_series(df['close'], 14)
    df['ema20'] = df['close'].ewm(span=20, adjust=False).mean()
    df['ema50'] = df['close'].ewm(span=50, adjust=False).mean()
    df['ema200'] = df['close'].ewm(span=200, adjust=False).mean()
    df['vol20'] = df['volume'].rolling(20).mean()
    df['rvol'] = df['volume'] / df['vol20']
    
    # 52w high with min_periods=40 so warm-up doesn't block early months
    df['high52w'] = df['high'].rolling(250, min_periods=40).max()
    df['dist_52w'] = (df['close'] / df['high52w']) - 1.0
    
    print(f"\n==================== {sym} ====================")
    
    # Let's inspect potential Ascending Triangle, W, Cup & Handle, or Base Breakouts
    for i in range(40, len(df)):
        dt = df.loc[i, 'date'].strftime('%Y-%m-%d')
        close = df.loc[i, 'close']
        high = df.loc[i, 'high']
        low = df.loc[i, 'low']
        open_ = df.loc[i, 'open']
        rvol = df.loc[i, 'rvol']
        rsi = df.loc[i, 'rsi']
        
        # Check window of last 20 to 50 bars
        for win_len in [25, 35, 45]:
            if i < win_len: continue
            w = df.loc[i-win_len:i-1]
            ceil = w['high'].max()
            flr = w['low'].min()
            depth = (ceil - flr) / flr
            
            # Did day i close break out above ceil?
            if close > ceil:
                # 1. Ascending Triangle Check:
                # Highs touch ceil at least 2 times within 2%
                touches = [idx for idx, row in w.iterrows() if row['high'] >= ceil * 0.98]
                # Lows ascending: compare first half min low vs second half min low
                half = len(w) // 2
                l1 = w.iloc[:half]['low'].min()
                l2 = w.iloc[half:]['low'].min()
                is_asc_tri = (len(touches) >= 2) and (l2 > l1 * 1.01) and (depth <= 0.20)
                
                # 2. Double Bottom (W) Check:
                # Two distinct lows within 2.5% of each other, intermediate peak
                l1_idx = w.iloc[:half]['low'].idxmin()
                l2_idx = w.iloc[half:]['low'].idxmin()
                l1_val = df.loc[l1_idx, 'low']
                l2_val = df.loc[l2_idx, 'low']
                is_w = False
                if l2_idx > l1_idx + 4 and abs(l2_val - l1_val) / l1_val <= 0.035:
                    mid_high = df.loc[l1_idx:l2_idx, 'high'].max()
                    if (mid_high - min(l1_val, l2_val)) / min(l1_val, l2_val) >= 0.06:
                        is_w = True
                
                # 3. Cup & Handle Check:
                # Rounded base, depth 8-30%, right rim near left rim, tight handle in upper half
                is_cup = False
                if win_len >= 35 and 0.08 <= depth <= 0.35:
                    left_rim = w.iloc[:10]['high'].max()
                    right_rim = w.iloc[-10:]['high'].max()
                    if abs(right_rim - left_rim) / left_rim <= 0.05:
                        cup_low = w['low'].min()
                        handle_low = w.iloc[-6:]['low'].min()
                        if handle_low >= cup_low + (left_rim - cup_low) * 0.4:
                            is_cup = True
                
                patterns = []
                if is_asc_tri: patterns.append("AscTriangle")
                if is_w: patterns.append("DoubleBottom(W)")
                if is_cup: patterns.append("CupHandle")
                
                if patterns:
                    c_range = high - low
                    body = abs(close - open_)
                    body_ratio = body / c_range if c_range > 0 else 0
                    close_loc = (close - low) / c_range if c_range > 0 else 0
                    candle_score = (close_loc * 0.5) + (body_ratio * 0.5)
                    vol_score = min(2.0, rvol) / 2.0
                    
                    print(f"[{dt}] Pattern={'+'.join(patterns)} | Close={close:.1f}, Ceil={ceil:.1f} | RSI={rsi:.1f}, RVOL={rvol:.2f} | CandleScore={candle_score:.2f}, VolScore={vol_score:.2f}")
                    break

if __name__ == '__main__':
    inspect_patterns('BHARTIARTL')
    inspect_patterns('RELIANCE')
