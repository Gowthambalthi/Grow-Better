import os
import json
import pandas as pd
import numpy as np

def scan_live_support_bounces():
    print("Scanning entire NSE liquid universe for active Engine 4 Support Bounces...")
    with open('data/universe_filtered.json') as f:
        u = json.load(f)
    symbols = [s['symbol'] for s in u['stocks']]
    
    candidates = []
    
    for sym in symbols:
        p = f'data/ohlcv_3y/{sym}.json'
        if not os.path.exists(p):
            continue
        try:
            with open(p) as f:
                d = json.load(f)
            candles = d.get('candles', [])
            if len(candles) < 100:
                continue
            df = pd.DataFrame(candles, columns=['date', 'open', 'high', 'low', 'close', 'volume'])
            df['date'] = pd.to_datetime(df['date'])
            df = df.sort_values('date').reset_index(drop=True)
            df['vol_sma20'] = df['volume'].rolling(20).mean()
            tr = np.maximum(df['high'] - df['low'], np.maximum(np.abs(df['high'] - df['close'].shift(1)), np.abs(df['low'] - df['close'].shift(1))))
            df['atr14'] = tr.rolling(14).mean()
            
            # Inspect the latest completed bar
            last_idx = len(df) - 1
            row = df.iloc[last_idx]
            close_p = row['close']
            open_p = row['open']
            high_p = row['high']
            low_p = row['low']
            vol = row['volume']
            vol_sma = row['vol_sma20']
            atr = row['atr14']
            
            if pd.isna(vol_sma) or vol_sma < 10000 or pd.isna(atr):
                continue
                
            # Must be a green candle or strong rejection wick
            if high_p == low_p:
                continue
            wick_ratio = (min(open_p, close_p) - low_p) / (high_p - low_p)
            is_green = close_p > open_p
            is_strong_reversal = (close_p - low_p) / (high_p - low_p) >= 0.50
            
            if not (is_green and is_strong_reversal):
                continue
                
            # Support floor search in prior [last_idx - 75 : last_idx - 15]
            prior_window = df.iloc[max(0, last_idx - 75) : last_idx - 15]
            if len(prior_window) < 25:
                continue
                
            floor_idx = prior_window['low'].idxmin()
            floor_price = prior_window.loc[floor_idx, 'low']
            floor_date = prior_window.loc[floor_idx, 'date'].strftime('%Y-%m-%d')
            
            # Check bounce from floor to ceiling
            rally_window = df.iloc[floor_idx : last_idx]
            ceiling_price = rally_window['high'].max()
            if ceiling_price < floor_price * 1.05:
                continue # Floor was never proven
                
            # Retest condition:
            # Recent low tested the floor within 2%
            recent_low = min(row['low'], df.iloc[last_idx - 1]['low'])
            if recent_low > floor_price * 1.025 or recent_low < floor_price * 0.98:
                continue
                
            # Current close above floor
            if close_p < floor_price:
                continue
                
            # Stop loss & R:R
            stop_loss = min(floor_price, low_p) - 0.5 * atr
            risk_pct = (close_p - stop_loss) / close_p * 100
            if risk_pct > 6.0 or risk_pct < 1.0:
                continue
                
            reward_pct = (ceiling_price - close_p) / close_p * 100
            rr_ratio = reward_pct / risk_pct
            if rr_ratio < 1.5:
                continue
                
            candidates.append({
                'symbol': sym,
                'current_price': close_p,
                'floor_price': floor_price,
                'floor_date': floor_date,
                'ceiling_price': ceiling_price,
                'stop_loss': round(stop_loss, 2),
                'risk_pct': round(risk_pct, 2),
                'reward_pct': round(reward_pct, 2),
                'rr_ratio': round(rr_ratio, 1),
                'volume_ratio': round(vol / vol_sma, 2),
                'candle_date': row['date'].strftime('%Y-%m-%d')
            })
        except Exception as e:
            continue
            
    print(f"\n=======================================================")
    print(f"      LIVE ENGINE 4 SUPPORT BOUNCE CANDIDATES         ")
    print(f"=======================================================")
    print(f"Found {len(candidates)} Active High-Conviction Support Bounces:")
    
    candidates = sorted(candidates, key=lambda x: x['rr_ratio'], reverse=True)
    for c in candidates[:15]:
        print(f"\n[{c['symbol']}] @ Rs {c['current_price']:.2f}")
        print(f"  Floor Level:   Rs {c['floor_price']:.2f} (Tested on {c['floor_date']})")
        print(f"  Ceiling Target: Rs {c['ceiling_price']:.2f} (+{c['reward_pct']}%)")
        print(f"  Stop Loss:     Rs {c['stop_loss']:.2f} (-{c['risk_pct']}%)")
        print(f"  Risk:Reward:   1 : {c['rr_ratio']}")
        print(f"  Volume Ratio:  {c['volume_ratio']}x SMA20")

if __name__ == '__main__':
    scan_live_support_bounces()
