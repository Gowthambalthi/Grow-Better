import os
import json
import math
import numpy as np
import pandas as pd

def calculate_wilson_ci(wins, total, confidence=0.95):
    if total == 0:
        return 0.0, 0.0, 0.0
    z = 1.95996
    p_hat = wins / total
    denom = 1 + (z**2) / total
    center = (p_hat + (z**2) / (2 * total)) / denom
    margin = (z * math.sqrt((p_hat * (1 - p_hat) / total) + ((z**2) / (4 * (total**2))))) / denom
    return p_hat, max(0.0, center - margin), min(1.0, center + margin)

def test_support_bounce_variants():
    print("Loading 3-year OHLCV data for institutional Support Bounce optimization...")
    with open('data/universe_filtered.json') as f:
        u = json.load(f)
    symbols = [s['symbol'] for s in u['stocks']]
    
    stock_dfs = {}
    for sym in symbols:
        p = f'data/ohlcv_3y/{sym}.json'
        if not os.path.exists(p):
            continue
        try:
            with open(p) as f:
                d = json.load(f)
            candles = d.get('candles', [])
            if len(candles) < 200:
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
            stock_dfs[sym] = df
        except:
            continue

    print(f"Loaded {len(stock_dfs)} stocks.")
    split_date = pd.to_datetime('2025-09-16')
    
    # We test 3 Models:
    # Model A: Double Bottom Reversal (W-Pattern, like TCS)
    #   - 2 distinct bottoms formed 15 to 60 days apart, within 1.5% of each other.
    #   - Second bottom forms a hammer or bullish engulfing candle.
    # Model B: Structural Multi-Touch Channel Floor (like TATATECH)
    #   - Floor tested >= 2 times previously and held.
    #   - Entry within 1.5% of floor, stop 1.5% below floor.
    # Model C: Liquidity Sweep & Reclaim (Wyckoff Spring)
    #   - Day dips below prior 30-day low (sweeps stops), but intraday rebounds and CLOSES back above the floor with high volume.
    
    for model_name in ['Double_Bottom_W', 'Multi_Touch_Floor', 'Wyckoff_Spring_Reclaim']:
        trades = []
        for sym, df in stock_dfs.items():
            n = len(df)
            last_trade = -99
            for i in range(80, n - 20):
                if i <= last_trade + 10:
                    continue
                row = df.iloc[i]
                c = row['close']
                o = row['open']
                h = row['high']
                l = row['low']
                v = row['volume']
                v_sma = row['vol_sma20']
                atr = row['atr14']
                
                if pd.isna(v_sma) or v_sma < 10000 or pd.isna(atr):
                    continue
                if c <= o: # Must be green candle
                    continue
                if h == l:
                    continue
                    
                lower_wick = (min(o, c) - l) / (h - l)
                body = (c - o) / (h - l)
                
                valid_setup = False
                floor_price = 0.0
                ceiling_price = 0.0
                
                if model_name == 'Double_Bottom_W':
                    # First bottom in [i-60 : i-15]
                    window = df.iloc[max(0, i-60) : i-12]
                    b1_idx = window['low'].idxmin()
                    b1_low = window.loc[b1_idx, 'low']
                    # intermediate peak between b1 and now
                    mid_peak = df.iloc[b1_idx : i]['high'].max()
                    if mid_peak >= b1_low * 1.07: # At least 7% rally between bottoms
                        # Current low tests b1 within 2.0%
                        if abs(l - b1_low) / b1_low <= 0.02 and c >= b1_low:
                            # Reversal candle: Hammer (lower wick >= 0.35) or strong green body
                            if lower_wick >= 0.35 or (c - l) / (h - l) >= 0.65:
                                valid_setup = True
                                floor_price = b1_low
                                ceiling_price = mid_peak
                                
                elif model_name == 'Multi_Touch_Floor':
                    # Multi-touch floor: at least 2 distinct touches in past 80 days
                    window = df.iloc[max(0, i-80) : i-5]
                    min_l = window['low'].min()
                    # Count how many daily lows touched within 1.5% of min_l
                    touches = (window['low'] <= min_l * 1.02) & (window['close'] >= min_l * 0.99)
                    if touches.sum() >= 2:
                        mid_peak = window['high'].max()
                        if mid_peak >= min_l * 1.06:
                            if abs(l - min_l) / min_l <= 0.02 and c >= min_l:
                                if (c - l) / (h - l) >= 0.60:
                                    valid_setup = True
                                    floor_price = min_l
                                    ceiling_price = mid_peak
                                    
                elif model_name == 'Wyckoff_Spring_Reclaim':
                    # Prior 30-day low
                    prior_30 = df.iloc[max(0, i-40) : i-1]
                    p_low = prior_30['low'].min()
                    mid_peak = prior_30['high'].max()
                    # Today dips BELOW p_low (sweep) but CLOSES ABOVE p_low (reclaim)
                    if l < p_low and c > p_low and mid_peak >= p_low * 1.05:
                        if lower_wick >= 0.40 and v >= 1.0 * v_sma: # Heavy volume spring
                            valid_setup = True
                            floor_price = p_low
                            ceiling_price = mid_peak
                            
                if not valid_setup:
                    continue
                    
                # Check stop and R:R
                stop_loss = floor_price - 0.4 * atr
                risk_pct = (c - stop_loss) / c
                if risk_pct > 0.045 or risk_pct < 0.012:
                    continue
                if (ceiling_price - c) / c < 1.5 * risk_pct:
                    continue
                    
                # Enter next day Open
                entry_row = df.iloc[i+1]
                entry_date = entry_row['date']
                entry_p = entry_row['open']
                stop_p = stop_loss
                t1_p = entry_p * 1.035
                runner_target = min(ceiling_price, entry_p * 1.15)
                
                # Manage trade
                hit_t1 = False
                t1_ret = 0.0
                for j in range(i+1, min(n, i+25)):
                    b = df.iloc[j]
                    if not hit_t1:
                        if b['low'] <= stop_p:
                            pnl = (min(b['open'], stop_p) - entry_p) / entry_p - 0.0028
                            trades.append({'date': entry_date, 'pnl': pnl, 'win': pnl > 0, 'reason': 'Stop', 'is_oos': entry_date >= split_date})
                            last_trade = j
                            break
                        elif b['high'] >= t1_p:
                            hit_t1 = True
                            t1_ret = (t1_p - entry_p) / entry_p - 0.0028
                            stop_p = entry_p * 1.0028
                    else:
                        if b['high'] >= runner_target:
                            t2_ret = (runner_target - entry_p) / entry_p - 0.0028
                            pnl = 0.5 * t1_ret + 0.5 * t2_ret
                            trades.append({'date': entry_date, 'pnl': pnl, 'win': True, 'reason': 'Ceiling Target', 'is_oos': entry_date >= split_date})
                            last_trade = j
                            break
                        elif b['low'] <= stop_p:
                            pnl = 0.5 * t1_ret
                            trades.append({'date': entry_date, 'pnl': pnl, 'win': True, 'reason': 'BE Stopped', 'is_oos': entry_date >= split_date})
                            last_trade = j
                            break
                else:
                    fb = df.iloc[min(n-1, i+24)]
                    if not hit_t1:
                        pnl = (fb['close'] - entry_p) / entry_p - 0.0028
                    else:
                        t2_ret = (fb['close'] - entry_p) / entry_p - 0.0028
                        pnl = 0.5 * t1_ret + 0.5 * t2_ret
                    trades.append({'date': entry_date, 'pnl': pnl, 'win': pnl > 0, 'reason': 'Time Exit', 'is_oos': entry_date >= split_date})
                    last_trade = i + 24
                    
        tdf = pd.DataFrame(trades)
        print(f"\n=======================================================")
        print(f"      MODEL: {model_name} (Total Trades: {len(tdf)})")
        print(f"=======================================================")
        if len(tdf) == 0:
            continue
        for sub_name, sub in [("ALL (3 Years)", tdf), ("IN-SAMPLE (2023-2025)", tdf[~tdf['is_oos']]), ("OUT-OF-SAMPLE (2025-2026)", tdf[tdf['is_oos']])]:
            nt = len(sub)
            if nt == 0:
                continue
            wins = sub[sub['win']]
            losses = sub[~sub['win']]
            wr, ci_l, ci_h = calculate_wilson_ci(len(wins), nt)
            tot_w = wins['pnl'].sum()
            tot_l = abs(losses['pnl'].sum()) if len(losses) > 0 else 1e-4
            pf = tot_w / tot_l
            print(f"[{sub_name}] Trades: {nt} ({nt/3.0:.1f}/yr) | Win Rate: {wr*100:.2f}% [{ci_l*100:.1f}%, {ci_h*100:.1f}%] | PF: {pf:.2f} | Avg Win: +{wins['pnl'].mean()*100:.2f}% | Avg Loss: {losses['pnl'].mean()*100:.2f}% | Exp: +{sub['pnl'].mean()*100:.2f}%")

if __name__ == '__main__':
    test_support_bounce_variants()
